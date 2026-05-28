from datetime import timedelta

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field
from sqlalchemy import or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.database import async_session, get_db
from app.models.entities import AgentTask, Digest, TrackedPaper, TrackerRun
from app.schemas.common import MessageResponse
from app.services.tracker_service import (
    current_tracker_period,
    get_or_create_tracker_run,
    list_tracked_feed,
    make_tracker_topic_key,
    normalize_tracker_mode,
    run_tracker_workflow,
)

router = APIRouter()


class TrackerRunRequest(BaseModel):
    subscription_id: int | None = None
    keywords: str | None = None
    arxiv_category: str | None = None
    max_results: int = 20
    brief_limit: int | None = None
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
    published: str | None = None
    categories: list | None = None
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
        "period_key": tracker_run.period_key,
    }


def _task_out(task: AgentTask | None) -> dict | None:
    if not task:
        return None
    return {
        "id": task.id,
        "status": task.status.value,
        "error_message": task.error_message,
        "created_at": task.created_at,
        "updated_at": task.updated_at,
    }


def _run_out(run: TrackerRun | None) -> dict | None:
    if not run:
        return None
    return {
        "id": run.id,
        "topic_key": run.topic_key,
        "mode": run.mode,
        "run_date": run.run_date,
        "period_key": run.period_key or run.run_date.isoformat(),
        "status": run.status.value,
        "task_id": run.task_id,
        "digest_id": run.digest_id,
        "subscription_id": run.subscription_id,
        "created_at": run.created_at,
        "updated_at": run.updated_at,
    }


def _digest_out(digest: Digest | None) -> dict | None:
    if not digest:
        return None
    return {
        "id": digest.id,
        "digest_type": digest.digest_type,
        "title": digest.title,
        "content_markdown": digest.content_markdown,
        "subscription_id": digest.subscription_id,
        "task_id": digest.task_id,
        "topic_key": digest.topic_key,
        "run_date": digest.run_date,
        "period_key": digest.period_key or (digest.run_date.isoformat() if digest.run_date else None),
        "created_at": digest.created_at,
    }


def _paper_out(paper) -> dict:
    if isinstance(paper, dict):
        return {
            "id": paper.get("id") or paper.get("arxiv_id"),
            "arxiv_id": paper.get("arxiv_id"),
            "title": paper.get("title", ""),
            "authors": paper.get("authors"),
            "abstract": paper.get("abstract"),
            "published": paper.get("published"),
            "categories": paper.get("categories"),
            "topic_tags": paper.get("topic_tags"),
            "relevance_score": paper.get("relevance_score"),
            "brief_markdown": paper.get("brief_markdown"),
            "pdf_url": paper.get("pdf_url"),
        }
    return {
        "id": paper.id,
        "arxiv_id": paper.arxiv_id,
        "title": paper.title,
        "authors": paper.authors,
        "abstract": paper.abstract,
        "published": paper.published,
        "categories": paper.categories,
        "topic_tags": paper.topic_tags,
        "relevance_score": paper.relevance_score,
        "brief_markdown": paper.brief_markdown,
        "pdf_url": paper.pdf_url,
    }


async def _papers_for_run(db: AsyncSession, run: TrackerRun, task: AgentTask | None, digest: Digest | None) -> list[dict]:
    result_papers = (task.result or {}).get("papers") if task and isinstance(task.result, dict) else None
    if isinstance(result_papers, list):
        return [_paper_out(p) for p in result_papers]

    arxiv_ids = digest.paper_ids if digest and isinstance(digest.paper_ids, list) else []
    if not arxiv_ids:
        return []
    result = await db.execute(
        select(TrackedPaper).where(
            TrackedPaper.subscription_id == run.subscription_id,
            TrackedPaper.arxiv_id.in_(arxiv_ids),
        )
    )
    by_arxiv_id = {paper.arxiv_id: paper for paper in result.scalars().all()}
    return [_paper_out(by_arxiv_id[arxiv_id]) for arxiv_id in arxiv_ids if arxiv_id in by_arxiv_id]


def _run_summary(task: AgentTask | None, papers: list[dict]) -> dict:
    result = task.result if task and isinstance(task.result, dict) else {}
    summary = result.get("summary") if isinstance(result.get("summary"), dict) else {}
    fetched_count = result.get("fetched_count", summary.get("fetched_count"))
    deduped_count = result.get("deduped_count", summary.get("deduped_count", len(papers)))
    tracked_count = result.get("tracked_count", summary.get("tracked_count", len(papers)))
    duplicate_count = result.get("duplicate_count", summary.get("duplicate_count"))
    if duplicate_count is None and fetched_count is not None and deduped_count is not None:
        duplicate_count = max(int(fetched_count) - int(deduped_count), 0)
    message = summary.get("message") or result.get("message")
    if not message:
        message = f"本次新增 {tracked_count} 篇论文" if tracked_count else "本次没有新增论文"
    return {
        "fetched_count": fetched_count,
        "deduped_count": deduped_count,
        "duplicate_count": duplicate_count,
        "tracked_count": tracked_count,
        "message": message,
    }


async def _run_detail(db: AsyncSession, run: TrackerRun | None) -> dict:
    if not run:
        return {"run": None, "task": None, "digest": None, "papers": [], "summary": {}}
    task = await db.get(AgentTask, run.task_id) if run.task_id else None
    digest = await db.get(Digest, run.digest_id) if run.digest_id else None
    papers = await _papers_for_run(db, run, task, digest)
    return {
        "run": _run_out(run),
        "task": _task_out(task),
        "digest": _digest_out(digest),
        "papers": papers,
        "summary": _run_summary(task, papers),
    }


async def _run_bg(task_id: int, payload: dict) -> None:
    async with async_session() as db:
        task = await db.get(AgentTask, task_id)
        if task:
            await run_tracker_workflow(db, task, **payload)


@router.get("/feed", response_model=list[TrackedPaperOut])
async def get_feed(subscription_id: int | None = None, db: AsyncSession = Depends(get_db)):
    return await list_tracked_feed(db, subscription_id)


@router.get("/runs/current")
async def get_current_run(
    subscription_id: int,
    mode: str = "daily",
    db: AsyncSession = Depends(get_db),
):
    normalized_mode = normalize_tracker_mode(mode)
    run_date, period_key = current_tracker_period(normalized_mode)
    topic_key = make_tracker_topic_key(subscription_id, None, None)
    legacy_period_filter = TrackerRun.run_date == run_date
    if normalized_mode == "weekly":
        legacy_period_filter = TrackerRun.run_date.between(run_date, run_date + timedelta(days=6))
    result = await db.execute(
        select(TrackerRun)
        .where(
            TrackerRun.topic_key == topic_key,
            TrackerRun.mode == normalized_mode,
            or_(
                TrackerRun.period_key == period_key,
                (TrackerRun.period_key.is_(None) & legacy_period_filter),
            ),
        )
        .order_by(TrackerRun.created_at.desc())
        .limit(1)
    )
    run = result.scalar_one_or_none()
    detail = await _run_detail(db, run)
    return {
        "period_key": period_key,
        "run_date": run_date,
        **detail,
    }


@router.get("/runs/history")
async def get_run_history(
    subscription_id: int,
    mode: str = "daily",
    limit: int = 30,
    db: AsyncSession = Depends(get_db),
):
    normalized_mode = normalize_tracker_mode(mode)
    topic_key = make_tracker_topic_key(subscription_id, None, None)
    result = await db.execute(
        select(TrackerRun)
        .where(
            TrackerRun.topic_key == topic_key,
            TrackerRun.mode == normalized_mode,
        )
        .order_by(TrackerRun.run_date.desc(), TrackerRun.created_at.desc())
        .limit(max(1, min(limit, 100)))
    )
    items = []
    for run in result.scalars().all():
        items.append(await _run_detail(db, run))
    return items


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
        "period_key": tracker_run.period_key,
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
