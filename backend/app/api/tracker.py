from fastapi import APIRouter, BackgroundTasks, Depends, HTTPException
from pydantic import BaseModel, Field
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.database import async_session
from app.core.database import get_db
from app.models.entities import AgentTask, TaskStatus
from app.schemas.common import MessageResponse
from app.services.tracker_service import list_tracked_feed, run_tracker_workflow

router = APIRouter()


class TrackerRunRequest(BaseModel):
    subscription_id: int | None = None
    keywords: str | None = None
    arxiv_category: str | None = None
    max_results: int = 20
    mode: str = Field(
        default="daily",
        description="daily|weekly|trends|fetch_only|recommend",
    )
    generate_briefs: bool = True
    use_library_recommend: bool = True


class TrackedPaperOut(BaseModel):
    id: int
    arxiv_id: str
    title: str
    authors: str | None
    abstract: str | None
    topic_tags: list | None
    relevance_score: float | None
    brief_markdown: str | None
    pdf_url: str | None

    model_config = {"from_attributes": True}


async def _run_bg(task_id: int, payload: dict) -> None:
    async with async_session() as db:
        task = await db.get(AgentTask, task_id)
        if task:
            await run_tracker_workflow(db, task, **payload)


@router.get("/feed", response_model=list[TrackedPaperOut])
async def get_feed(subscription_id: int | None = None, db: AsyncSession = Depends(get_db)):
    return await list_tracked_feed(db, subscription_id)


@router.post("/run", response_model=MessageResponse)
async def run_tracker(
    body: TrackerRunRequest,
    background_tasks: BackgroundTasks,
    db: AsyncSession = Depends(get_db),
):
    if not body.subscription_id and not body.keywords:
        raise HTTPException(400, "需要 subscription_id 或 keywords")

    task = AgentTask(
        task_type=f"tracker_{body.mode}",
        status=TaskStatus.pending,
        input_payload=body.model_dump(),
    )
    db.add(task)
    await db.commit()
    await db.refresh(task)

    payload = {
        "mode": body.mode,
        "subscription_id": body.subscription_id,
        "keywords": body.keywords,
        "arxiv_category": body.arxiv_category,
        "max_results": body.max_results,
        "generate_briefs": body.generate_briefs,
        "use_library_recommend": body.use_library_recommend,
    }

    try:
        await run_tracker_workflow(db, task, **payload)
        msg = f"TrackerAgent 已完成（模式: {body.mode}），可在任务轨迹查看工具调用"
    except Exception:
        background_tasks.add_task(_run_bg, task.id, payload)
        msg = f"TrackerAgent 已启动（模式: {body.mode}）"

    return MessageResponse(message=msg, task_id=task.id)
