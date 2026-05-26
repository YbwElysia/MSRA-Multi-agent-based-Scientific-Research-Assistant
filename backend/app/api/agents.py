import asyncio

from fastapi import APIRouter, BackgroundTasks, Depends, HTTPException
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.database import async_session, get_db
from app.models.entities import AgentTask, Artifact, Paper, TaskStatus
from app.schemas.common import AgentTaskOut, MessageResponse, PipelineRequest, QARequest
from app.services.pipeline import get_task_with_traces, run_full_pipeline, run_qa_task
from app.services.task_cancellation import register_pipeline_task, unregister_pipeline_task

router = APIRouter()

PIPELINE_ARTIFACTS = {
    "understand": "understanding",
    "implement": "implementation",
    "code": "code",
    "present": "presentation",
}
GOAL_ORDER = ["understand", "implement", "code", "present"]
PIPELINE_LOCKS: dict[int, asyncio.Lock] = {}


def _paper_pipeline_lock(paper_id: int) -> asyncio.Lock:
    lock = PIPELINE_LOCKS.get(paper_id)
    if lock is None:
        lock = asyncio.Lock()
        PIPELINE_LOCKS[paper_id] = lock
    return lock


async def _run_pipeline_background(task_id: int, goals: list[str]) -> None:
    async with async_session() as db:
        task = await db.get(AgentTask, task_id)
        if not task or not task.paper_id:
            return
        paper = await db.get(Paper, task.paper_id)
        current_task = asyncio.current_task()
        if paper and current_task:
            register_pipeline_task(paper.id, current_task)
        try:
            if paper:
                await run_full_pipeline(db, task, paper, goals)
        except asyncio.CancelledError:
            await db.rollback()
        finally:
            if paper and current_task:
                unregister_pipeline_task(paper.id, current_task)


@router.get("/tasks/{task_id}", response_model=AgentTaskOut)
async def get_task(task_id: int, db: AsyncSession = Depends(get_db)):
    task = await get_task_with_traces(db, task_id)
    if not task:
        raise HTTPException(404, "任务不存在")
    return task


@router.get("/papers/{paper_id}/running")
async def get_running_pipeline_task(paper_id: int, db: AsyncSession = Depends(get_db)):
    paper = await db.get(Paper, paper_id)
    if not paper:
        raise HTTPException(404, "论文不存在")

    result = await db.execute(
        select(AgentTask)
        .where(
            AgentTask.paper_id == paper_id,
            AgentTask.task_type == "full_pipeline",
            AgentTask.status.in_([TaskStatus.pending, TaskStatus.running]),
        )
        .order_by(AgentTask.created_at.desc())
        .limit(1)
    )
    task = result.scalar_one_or_none()
    if not task:
        return {"task_id": None, "status": None, "goals": []}

    payload = task.input_payload or {}
    return {
        "task_id": task.id,
        "status": task.status.value,
        "goals": payload.get("goals") or [],
    }


@router.post("/qa", response_model=MessageResponse)
async def start_qa(body: QARequest, db: AsyncSession = Depends(get_db)):
    paper = await db.get(Paper, body.paper_id)
    if not paper:
        raise HTTPException(404, "论文不存在")
    if paper.parse_status != "completed" and not paper.parsed_markdown:
        raise HTTPException(400, "请等待 PDF 解析完成")

    task = AgentTask(
        task_type="paper_qa",
        status=TaskStatus.pending,
        paper_id=body.paper_id,
        input_payload={"question": body.question},
    )
    db.add(task)
    await db.commit()
    await db.refresh(task)

    await run_qa_task(db, task, paper, body.question)
    return MessageResponse(message="RAG + Analyst 智能体问答已完成", task_id=task.id)


@router.get("/paper/{paper_id}/active-task")
async def get_active_pipeline_task(paper_id: int, db: AsyncSession = Depends(get_db)):
    result = await db.execute(
        select(AgentTask)
        .where(
            AgentTask.paper_id == paper_id,
            AgentTask.task_type == "full_pipeline",
            AgentTask.status.in_([TaskStatus.pending, TaskStatus.running]),
        )
        .order_by(AgentTask.created_at.desc())
        .limit(1)
    )
    task = result.scalar_one_or_none()
    if not task:
        return {"task": None}
    return {
        "task": {
            "id": task.id,
            "status": task.status.value,
            "goals": (task.input_payload or {}).get("goals") or [],
        }
    }


@router.post("/pipeline", response_model=MessageResponse)
async def start_pipeline(
    body: PipelineRequest,
    background_tasks: BackgroundTasks,
    db: AsyncSession = Depends(get_db),
):
    """Start the full paper-analysis pipeline once per paper."""
    paper = await db.get(Paper, body.paper_id)
    if not paper:
        raise HTTPException(404, "论文不存在")

    async with _paper_pipeline_lock(body.paper_id):
        requested_goals = body.goals or GOAL_ORDER
        goals = [g for g in GOAL_ORDER if g in requested_goals]
        existing_task = await db.execute(
            select(AgentTask)
            .where(
                AgentTask.paper_id == body.paper_id,
                AgentTask.task_type == "full_pipeline",
                AgentTask.status.in_([TaskStatus.pending, TaskStatus.running]),
            )
            .order_by(AgentTask.created_at.desc())
            .limit(1)
        )
        if task := existing_task.scalar_one_or_none():
            return MessageResponse(
                message="该论文已有分析任务正在执行，已复用现有任务",
                task_id=task.id,
                data={"reused": True, "status": task.status.value},
            )

        required_types = {PIPELINE_ARTIFACTS[g] for g in goals if g in PIPELINE_ARTIFACTS}
        existing_types: set[str] = set()
        if required_types:
            artifact_rows = await db.execute(
                select(Artifact.artifact_type).where(
                    Artifact.paper_id == body.paper_id,
                    Artifact.artifact_type.in_(required_types),
                )
            )
            existing_types = set(artifact_rows.scalars().all())
            if required_types.issubset(existing_types):
                completed_task = await db.execute(
                    select(AgentTask)
                    .where(
                        AgentTask.paper_id == body.paper_id,
                        AgentTask.task_type == "full_pipeline",
                        AgentTask.status == TaskStatus.completed,
                    )
                    .order_by(AgentTask.created_at.desc())
                    .limit(1)
                )
                task = completed_task.scalar_one_or_none()
                return MessageResponse(
                    message="该论文已经生成过对应成果，本次不再重复分析",
                    task_id=task.id if task else None,
                    data={"reused": True, "already_completed": True},
                )

        goals = [g for g in goals if PIPELINE_ARTIFACTS.get(g) not in existing_types]
        if not goals:
            return MessageResponse(
                message="Requested artifacts already exist; skip duplicate pipeline run.",
                task_id=None,
                data={"reused": True, "already_completed": True},
            )

        task = AgentTask(
            task_type="full_pipeline",
            status=TaskStatus.pending,
            paper_id=body.paper_id,
            input_payload={"goals": goals},
        )
        db.add(task)
        await db.commit()
        await db.refresh(task)

    background_tasks.add_task(_run_pipeline_background, task.id, goals)
    return MessageResponse(
        message="已启动 LangGraph 多智能体流水线（后台执行，可在任务页查看轨迹）",
        task_id=task.id,
    )


@router.post("/understand", response_model=MessageResponse)
async def understand_only(
    body: PipelineRequest, background_tasks: BackgroundTasks, db: AsyncSession = Depends(get_db)
):
    body.goals = ["understand"]
    return await start_pipeline(body, background_tasks, db)


@router.post("/implement", response_model=MessageResponse)
async def implement_only(
    body: PipelineRequest, background_tasks: BackgroundTasks, db: AsyncSession = Depends(get_db)
):
    body.goals = ["understand", "implement"]
    return await start_pipeline(body, background_tasks, db)


@router.post("/code", response_model=MessageResponse)
async def code_only(
    body: PipelineRequest, background_tasks: BackgroundTasks, db: AsyncSession = Depends(get_db)
):
    body.goals = ["understand", "implement", "code"]
    return await start_pipeline(body, background_tasks, db)


@router.post("/present", response_model=MessageResponse)
async def present_only(
    body: PipelineRequest, background_tasks: BackgroundTasks, db: AsyncSession = Depends(get_db)
):
    body.goals = ["understand", "implement", "present"]
    return await start_pipeline(body, background_tasks, db)
