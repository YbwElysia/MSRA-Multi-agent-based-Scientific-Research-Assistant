from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.database import async_session, get_db
from app.models.entities import AgentTask
from app.schemas.common import MessageResponse
from app.services.tracker_service import get_or_create_tracker_run, list_tracked_feed, run_tracker_workflow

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


def _run_response_data(tracker_run, task: AgentTask, reused: bool) -> dict:
    return {
        "reused": reused,
        "status": task.status.value,
        "tracker_run_id": tracker_run.id,
        "digest_id": tracker_run.digest_id,
    }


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
    db: AsyncSession = Depends(get_db),
):
    if not body.subscription_id and not body.keywords:
        raise HTTPException(400, "需要 subscription_id 或 keywords")

    tracker_run, task, reused = await get_or_create_tracker_run(db, **body.model_dump())
    payload = {
        **(task.input_payload or body.model_dump()),
        "tracker_run_id": tracker_run.id,
        "topic_key": tracker_run.topic_key,
        "run_date": tracker_run.run_date,
    }

    if reused:
        return MessageResponse(
            message=f"TrackerAgent 今日已有任务（模式: {body.mode}），已复用现有任务",
            task_id=task.id,
            data=_run_response_data(tracker_run, task, True),
        )

    try:
        await run_tracker_workflow(db, task, **payload)
    except Exception as e:
        raise HTTPException(500, str(e)) from e

    await db.refresh(tracker_run)
    await db.refresh(task)
    return MessageResponse(
        message=f"TrackerAgent 已完成（模式: {body.mode}），可在任务轨迹查看工具调用",
        task_id=task.id,
        data=_run_response_data(tracker_run, task, False),
    )
