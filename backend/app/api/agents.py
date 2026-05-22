from fastapi import APIRouter, BackgroundTasks, Depends, HTTPException
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.database import async_session, get_db
from app.models.entities import AgentTask, Paper, TaskStatus
from app.schemas.common import AgentTaskOut, MessageResponse, PipelineRequest, QARequest
from app.services.pipeline import get_task_with_traces, run_full_pipeline, run_qa_task
router = APIRouter()


async def _run_pipeline_background(task_id: int, goals: list[str]) -> None:
    async with async_session() as db:
        task = await db.get(AgentTask, task_id)
        if not task or not task.paper_id:
            return
        paper = await db.get(Paper, task.paper_id)
        if paper:
            await run_full_pipeline(db, task, paper, goals)


@router.get("/tasks/{task_id}", response_model=AgentTaskOut)
async def get_task(task_id: int, db: AsyncSession = Depends(get_db)):
    task = await get_task_with_traces(db, task_id)
    if not task:
        raise HTTPException(404, "任务不存在")
    return task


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


@router.post("/pipeline", response_model=MessageResponse)
async def start_pipeline(
    body: PipelineRequest,
    background_tasks: BackgroundTasks,
    db: AsyncSession = Depends(get_db),
):
    """全链路智能体：理解 → 实现提取 → 代码 → 讲解。"""
    paper = await db.get(Paper, body.paper_id)
    if not paper:
        raise HTTPException(404, "论文不存在")

    goals = body.goals or ["understand", "implement", "code", "present"]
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
