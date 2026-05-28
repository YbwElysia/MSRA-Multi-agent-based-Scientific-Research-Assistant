from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import delete, func, or_, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.database import get_db
from app.models.entities import Digest, Subscription, TrackedPaper, TrackerAutomation, TrackerRun
from app.schemas.common import MessageResponse, SubscriptionCreate, SubscriptionOut, SubscriptionUpdate
from app.services.tracker_service import get_or_create_tracker_run, run_tracker_workflow

router = APIRouter()


@router.get("")
async def list_subscriptions(
    q: str | None = None,
    page: int | None = None,
    page_size: int | None = None,
    db: AsyncSession = Depends(get_db),
):
    filters = []
    if q:
        pattern = f"%{q.strip()}%"
        filters.append(
            or_(
                Subscription.name.like(pattern),
                Subscription.keywords.like(pattern),
                Subscription.arxiv_category.like(pattern),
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
    sub = Subscription(
        name=body.name,
        keywords=body.keywords,
        arxiv_category=body.arxiv_category,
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
    if not sub:
        raise HTTPException(404, "订阅不存在")
    sub.name = body.name
    sub.keywords = body.keywords
    sub.arxiv_category = body.arxiv_category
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
    if not sub:
        raise HTTPException(404, "订阅不存在")

    automations = await db.execute(select(TrackerAutomation))
    for automation in automations.scalars().all():
        ids = [int(x) for x in (automation.subscription_ids or []) if int(x) != sub_id]
        automation.subscription_ids = ids
        if not ids:
            automation.is_enabled = False
            automation.next_run_at = None

    await db.execute(update(TrackerRun).where(TrackerRun.subscription_id == sub_id).values(subscription_id=None))
    await db.execute(update(Digest).where(Digest.subscription_id == sub_id).values(subscription_id=None))
    await db.execute(delete(TrackedPaper).where(TrackedPaper.subscription_id == sub_id))
    await db.delete(sub)
    await db.commit()
    return MessageResponse(message="订阅已删除", data={"deleted_id": sub_id})


def _limits_for_mode(sub: Subscription, mode: str) -> tuple[int, int]:
    if mode == "weekly":
        return sub.weekly_fetch_limit or 40, sub.weekly_brief_limit or 12
    return sub.daily_fetch_limit or 20, sub.daily_brief_limit or 5


@router.post("/{sub_id}/run-digest", response_model=MessageResponse)
async def run_digest(
    sub_id: int,
    db: AsyncSession = Depends(get_db),
    mode: str = "daily",
):
    sub = await db.get(Subscription, sub_id)
    if not sub:
        raise HTTPException(404, "订阅不存在")
    fetch_limit, brief_limit = _limits_for_mode(sub, mode)

    run_kwargs = {
        "mode": mode,
        "subscription_id": sub_id,
        "keywords": sub.keywords,
        "arxiv_category": sub.arxiv_category,
        "max_results": fetch_limit,
        "brief_limit": brief_limit,
        "generate_briefs": True,
        "use_library_recommend": True,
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

    try:
        await run_tracker_workflow(db, task, **payload)
    except Exception as e:
        await db.refresh(task)
        err = task.error_message or str(e)
        if "no such column" in err.lower() or "no such table" in err.lower():
            err = f"{err} - 请完全退出应用后重新启动 start_app.bat（将自动升级数据库）"
        raise HTTPException(500, err) from e

    await db.refresh(tracker_run)
    await db.refresh(task)
    return MessageResponse(
        message=f"TrackerAgent 已完成（模式: {mode}）",
        task_id=task.id,
        data={
            "reused": False,
            "status": task.status.value,
            "tracker_run_id": tracker_run.id,
            "digest_id": tracker_run.digest_id,
            "period_key": tracker_run.period_key,
        },
    )
