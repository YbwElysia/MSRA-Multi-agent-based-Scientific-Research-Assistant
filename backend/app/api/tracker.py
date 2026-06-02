from datetime import timedelta

from fastapi import APIRouter, BackgroundTasks, Depends, HTTPException
from pydantic import BaseModel, Field
from sqlalchemy import func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.database import async_session, get_db
from app.models.entities import AgentTask, Digest, Subscription, TaskStatus, TrackedPaper, TrackerRun
from app.schemas.common import MessageResponse
from app.services.subscription_strategy import subscription_search_query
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


def _limits_for_mode(sub: Subscription, mode: str) -> tuple[int, int]:
    if mode in ("weekly", "trends"):
        return sub.weekly_fetch_limit or 15, sub.weekly_brief_limit or 4
    return sub.daily_fetch_limit or 5, sub.daily_brief_limit or 2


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
        "error_message": run.error_message,
        "trigger_type": run.trigger_type or "manual",
        "started_at": run.started_at,
        "finished_at": run.finished_at,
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


def _run_summary_from_task(task: AgentTask | None) -> dict:
    result = task.result if task and isinstance(task.result, dict) else {}
    summary = result.get("summary") if isinstance(result.get("summary"), dict) else {}
    return {
        "fetched_count": result.get("fetched_count", summary.get("fetched_count")),
        "deduped_count": result.get("deduped_count", summary.get("deduped_count")),
        "duplicate_count": result.get("duplicate_count", summary.get("duplicate_count")),
        "tracked_count": result.get("tracked_count", summary.get("tracked_count")),
        "message": result.get("message", summary.get("message")),
        "partial": result.get("partial", summary.get("partial")),
        "partial_reason": result.get("partial_reason", summary.get("partial_reason")),
        "arxiv_fetch": result.get("arxiv_fetch", summary.get("arxiv_fetch")),
    }


def _mode_label(mode: str) -> str:
    return {
        "daily": "日报",
        "weekly": "周报",
        "trends": "趋势分析",
        "fetch_only": "仅采集",
        "recommend": "推荐",
    }.get(mode, mode)


def _status_label(status: str) -> str:
    return {
        "pending": "排队中",
        "running": "运行中",
        "completed": "已完成",
        "failed": "失败",
    }.get(status, status)


def _record_out(run: TrackerRun, task: AgentTask | None, sub: Subscription | None) -> dict:
    status = task.status.value if task else run.status.value
    payload = run.input_payload or (task.input_payload if task else {}) or {}
    error_message = run.error_message or (task.error_message if task else None)
    return {
        "id": run.id,
        "task_id": task.id if task else run.task_id,
        "mode": run.mode,
        "mode_label": _mode_label(run.mode),
        "status": status,
        "status_label": _status_label(status),
        "subscription_id": run.subscription_id,
        "subscription_name": sub.name if sub else None,
        "topic_key": run.topic_key,
        "run_date": run.run_date,
        "period_key": run.period_key or run.run_date.isoformat(),
        "trigger_type": run.trigger_type or payload.get("trigger_type") or "manual",
        "submitted_at": run.created_at,
        "started_at": run.started_at,
        "finished_at": run.finished_at,
        "updated_at": run.updated_at,
        "digest_id": run.digest_id,
        "input_payload": payload,
        "summary": _run_summary_from_task(task),
        "error_message": error_message,
    }


async def _run_detail(db: AsyncSession, run: TrackerRun | None) -> dict:
    if not run:
        return {"run": None, "task": None, "digest": None, "papers": [], "summary": {}, "record": None}
    task = await db.get(AgentTask, run.task_id) if run.task_id else None
    digest = await db.get(Digest, run.digest_id) if run.digest_id else None
    sub = await db.get(Subscription, run.subscription_id) if run.subscription_id else None
    papers = await _papers_for_run(db, run, task, digest)
    return {
        "run": _run_out(run),
        "task": _task_out(task),
        "digest": _digest_out(digest),
        "papers": papers,
        "summary": _run_summary(task, papers),
        "record": _record_out(run, task, sub),
    }


async def _run_bg(task_id: int, payload: dict) -> None:
    async with async_session() as db:
        task = await db.get(AgentTask, task_id)
        if task:
            await run_tracker_workflow(db, task, **payload)


@router.get("/feed", response_model=list[TrackedPaperOut])
async def get_feed(subscription_id: int | None = None, db: AsyncSession = Depends(get_db)):
    return await list_tracked_feed(db, subscription_id)


@router.get("/runs")
async def list_tracker_runs(
    page: int = 1,
    page_size: int = 20,
    mode: str | None = None,
    status: str | None = None,
    subscription_id: int | None = None,
    trigger_type: str | None = None,
    keyword: str | None = None,
    db: AsyncSession = Depends(get_db),
):
    current_page = max(1, page)
    current_page_size = max(1, min(page_size, 100))
    filters = []
    if mode:
        filters.append(TrackerRun.mode == normalize_tracker_mode(mode))
    if status:
        filters.append(TrackerRun.status == status)
    if subscription_id:
        filters.append(TrackerRun.subscription_id == subscription_id)
    if trigger_type:
        filters.append(TrackerRun.trigger_type == trigger_type)
    if keyword:
        pattern = f"%{keyword.strip()}%"
        filters.append(
            or_(
                TrackerRun.topic_key.like(pattern),
                Subscription.name.like(pattern),
                Subscription.user_query.like(pattern),
                Subscription.search_query.like(pattern),
            )
        )

    base = (
        select(TrackerRun, AgentTask, Subscription)
        .outerjoin(AgentTask, TrackerRun.task_id == AgentTask.id)
        .outerjoin(Subscription, TrackerRun.subscription_id == Subscription.id)
        .where(*filters)
    )
    total_result = await db.execute(
        select(func.count())
        .select_from(TrackerRun)
        .outerjoin(Subscription, TrackerRun.subscription_id == Subscription.id)
        .where(*filters)
    )
    total = total_result.scalar_one()
    result = await db.execute(
        base.order_by(TrackerRun.created_at.desc())
        .offset((current_page - 1) * current_page_size)
        .limit(current_page_size)
    )
    return {
        "items": [_record_out(run, task, sub) for run, task, sub in result.all()],
        "total": total,
        "page": current_page,
        "page_size": current_page_size,
    }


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


@router.post("/runs/{run_id}/refresh", response_model=MessageResponse)
async def refresh_tracker_run(
    run_id: int,
    background_tasks: BackgroundTasks,
    db: AsyncSession = Depends(get_db),
):
    run = await db.get(TrackerRun, run_id)
    if not run:
        raise HTTPException(404, "任务记录不存在")
    if not run.subscription_id:
        raise HTTPException(400, "仅支持刷新订阅任务")
    sub = await db.get(Subscription, run.subscription_id)
    if not sub or sub.deleted_at:
        raise HTTPException(404, "订阅不存在")

    fetch_limit, brief_limit = _limits_for_mode(sub, run.mode)
    run_kwargs = {
        "mode": run.mode,
        "subscription_id": sub.id,
        "keywords": subscription_search_query(sub),
        "arxiv_category": sub.arxiv_category,
        "max_results": fetch_limit,
        "brief_limit": brief_limit,
        "generate_briefs": True,
        "use_library_recommend": True,
        "trigger_type": "manual_refresh",
        "force_refresh": True,
    }
    payload = {
        **run_kwargs,
        "topic_key": run.topic_key,
        "run_date": run.run_date.isoformat(),
        "period_key": run.period_key or run.run_date.isoformat(),
    }
    task = AgentTask(
        task_type=f"tracker_{run.mode}_refresh",
        status=TaskStatus.pending,
        input_payload=payload,
    )
    db.add(task)
    await db.flush()
    run.task_id = task.id
    run.status = TaskStatus.pending
    run.input_payload = payload
    run.error_message = None
    run.trigger_type = "manual_refresh"
    run.started_at = None
    run.finished_at = None
    await db.commit()
    await db.refresh(run)
    await db.refresh(task)

    payload = {
        **(task.input_payload or payload),
        "tracker_run_id": run.id,
        "topic_key": run.topic_key,
        "run_date": run.run_date,
        "period_key": run.period_key,
    }
    background_tasks.add_task(_run_bg, task.id, payload)
    return MessageResponse(
        message="重新采集任务已排队",
        task_id=task.id,
        data=_run_response_data(run, task, False),
    )


@router.get("/runs/{run_id}")
async def get_tracker_run_detail(run_id: int, db: AsyncSession = Depends(get_db)):
    run = await db.get(TrackerRun, run_id)
    if not run:
        raise HTTPException(404, "任务记录不存在")
    return await _run_detail(db, run)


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
