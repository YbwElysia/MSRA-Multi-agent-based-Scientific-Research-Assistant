from datetime import datetime

from fastapi import APIRouter, BackgroundTasks, Depends, HTTPException
from sqlalchemy import func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.database import async_session, get_db
from app.models.entities import AgentTask, Subscription, TrackerAutomation
from app.schemas.common import MessageResponse, SubscriptionCreate, SubscriptionOut, SubscriptionUpdate
from app.services.subscription_strategy import (
    generate_subscription_strategy,
    normalize_arxiv_category,
    subscription_search_query,
)
from app.services.tracker_service import clamp_tracking_limit, get_or_create_tracker_run, run_tracker_workflow

router = APIRouter()


async def _run_digest_background(task_id: int, payload: dict) -> None:
    async with async_session() as db:
        task = await db.get(AgentTask, task_id)
        if task:
            await run_tracker_workflow(db, task, **payload)


@router.get("")
async def list_subscriptions(
    q: str | None = None,
    page: int | None = None,
    page_size: int | None = None,
    db: AsyncSession = Depends(get_db),
):
    filters = [Subscription.deleted_at.is_(None)]
    if q:
        pattern = f"%{q.strip()}%"
        filters.append(
            or_(
                Subscription.name.like(pattern),
                Subscription.keywords.like(pattern),
                Subscription.user_query.like(pattern),
                Subscription.search_query.like(pattern),
                Subscription.arxiv_category.like(pattern),
                Subscription.arxiv_category_label.like(pattern),
            )
        )
    base = select(Subscription).where(*filters).order_by(Subscription.id.desc())
    if page is None and page_size is None:
        r = await db.execute(base)
        return list(r.scalars().all())

    current_page = max(1, page or 1)
    current_page_size = max(1, min(page_size or 10, 100))
    total_result = await db.execute(select(func.count()).select_from(Subscription).where(*filters))
    total = total_result.scalar_one()
    r = await db.execute(base.offset((current_page - 1) * current_page_size).limit(current_page_size))
    return {
        "items": list(r.scalars().all()),
        "total": total,
        "page": current_page,
        "page_size": current_page_size,
    }


@router.post("", response_model=SubscriptionOut)
async def create_subscription(body: SubscriptionCreate, db: AsyncSession = Depends(get_db)):
    try:
        category, category_label = normalize_arxiv_category(body.arxiv_category)
    except ValueError as exc:
        raise HTTPException(400, str(exc)) from exc
    search_query, strategy = await generate_subscription_strategy(
        name=body.name,
        arxiv_category=category,
        arxiv_category_label=category_label,
        user_query=body.user_query or body.keywords or "",
    )
    sub = Subscription(
        name=body.name,
        keywords=body.user_query or body.keywords or "",
        user_query=body.user_query or body.keywords or "",
        search_query=search_query,
        query_strategy=strategy,
        arxiv_category=category,
        arxiv_category_label=category_label,
        daily_fetch_limit=body.daily_fetch_limit,
        daily_brief_limit=body.daily_brief_limit,
        weekly_fetch_limit=body.weekly_fetch_limit,
        weekly_brief_limit=body.weekly_brief_limit,
    )
    db.add(sub)
    await db.commit()
    await db.refresh(sub)
    return sub


@router.put("/{sub_id}", response_model=SubscriptionOut)
async def update_subscription(
    sub_id: int,
    body: SubscriptionUpdate,
    db: AsyncSession = Depends(get_db),
):
    sub = await db.get(Subscription, sub_id)
    if not sub or sub.deleted_at:
        raise HTTPException(404, "订阅不存在")
    try:
        category, category_label = normalize_arxiv_category(body.arxiv_category)
    except ValueError as exc:
        raise HTTPException(400, str(exc)) from exc
    search_query, strategy = await generate_subscription_strategy(
        name=body.name,
        arxiv_category=category,
        arxiv_category_label=category_label,
        user_query=body.user_query or body.keywords or "",
    )
    sub.name = body.name
    sub.keywords = body.user_query or body.keywords or ""
    sub.user_query = body.user_query or body.keywords or ""
    sub.search_query = search_query
    sub.query_strategy = strategy
    sub.arxiv_category = category
    sub.arxiv_category_label = category_label
    sub.is_active = body.is_active
    sub.daily_fetch_limit = body.daily_fetch_limit
    sub.daily_brief_limit = body.daily_brief_limit
    sub.weekly_fetch_limit = body.weekly_fetch_limit
    sub.weekly_brief_limit = body.weekly_brief_limit
    await db.commit()
    await db.refresh(sub)
    return sub


@router.delete("/{sub_id}", response_model=MessageResponse)
async def delete_subscription(sub_id: int, db: AsyncSession = Depends(get_db)):
    sub = await db.get(Subscription, sub_id)
    if not sub or sub.deleted_at:
        raise HTTPException(404, "订阅不存在")

    automations = await db.execute(select(TrackerAutomation))
    for automation in automations.scalars().all():
        ids = [int(x) for x in (automation.subscription_ids or []) if int(x) != sub_id]
        automation.subscription_ids = ids
        if not ids:
            automation.is_enabled = False
            automation.next_run_at = None

    sub.is_active = False
    sub.deleted_at = datetime.now()
    await db.commit()
    return MessageResponse(message="订阅已删除", data={"deleted_id": sub_id})


def _limits_for_mode(sub: Subscription, mode: str) -> tuple[int, int]:
    if mode == "weekly":
        fetch_limit = clamp_tracking_limit(sub.weekly_fetch_limit)
        return fetch_limit, min(clamp_tracking_limit(sub.weekly_brief_limit), fetch_limit)
    fetch_limit = clamp_tracking_limit(sub.daily_fetch_limit)
    return fetch_limit, min(clamp_tracking_limit(sub.daily_brief_limit), fetch_limit)


@router.post("/{sub_id}/run-digest", response_model=MessageResponse)
async def run_digest(
    sub_id: int,
    background_tasks: BackgroundTasks,
    db: AsyncSession = Depends(get_db),
    mode: str = "daily",
):
    sub = await db.get(Subscription, sub_id)
    if not sub or sub.deleted_at:
        raise HTTPException(404, "订阅不存在")
    fetch_limit, brief_limit = _limits_for_mode(sub, mode)

    run_kwargs = {
        "mode": mode,
        "subscription_id": sub_id,
        "keywords": subscription_search_query(sub),
        "arxiv_category": sub.arxiv_category,
        "max_results": fetch_limit,
        "brief_limit": brief_limit,
        "generate_briefs": True,
        "use_library_recommend": True,
        "trigger_type": "manual",
    }
    tracker_run, task, reused = await get_or_create_tracker_run(db, **run_kwargs)
    payload = {
        **(task.input_payload or run_kwargs),
        "tracker_run_id": tracker_run.id,
        "topic_key": tracker_run.topic_key,
        "run_date": tracker_run.run_date,
        "period_key": tracker_run.period_key,
    }

    if reused:
        return MessageResponse(
            message=f"TrackerAgent 今日已有任务（模式: {mode}），已复用现有任务",
            task_id=task.id,
            data={
                "reused": True,
                "status": task.status.value,
                "tracker_run_id": tracker_run.id,
                "digest_id": tracker_run.digest_id,
                "period_key": tracker_run.period_key,
            },
        )

    background_tasks.add_task(_run_digest_background, task.id, payload)
    return MessageResponse(
        message=f"TrackerAgent 任务已排队（模式: {mode}）",
        task_id=task.id,
        data={
            "reused": False,
            "status": task.status.value,
            "tracker_run_id": tracker_run.id,
            "digest_id": None,
            "period_key": tracker_run.period_key,
        },
    )
