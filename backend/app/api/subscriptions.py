from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.database import get_db
from app.models.entities import Subscription
from app.schemas.common import MessageResponse, SubscriptionCreate, SubscriptionOut
from app.services.tracker_service import get_or_create_tracker_run, run_tracker_workflow

router = APIRouter()


@router.get("", response_model=list[SubscriptionOut])
async def list_subscriptions(db: AsyncSession = Depends(get_db)):
    r = await db.execute(select(Subscription).order_by(Subscription.id.desc()))
    return list(r.scalars().all())


@router.post("", response_model=SubscriptionOut)
async def create_subscription(body: SubscriptionCreate, db: AsyncSession = Depends(get_db)):
    sub = Subscription(
        name=body.name,
        keywords=body.keywords,
        arxiv_category=body.arxiv_category,
    )
    db.add(sub)
    await db.commit()
    await db.refresh(sub)
    return sub


@router.post("/{sub_id}/run-digest", response_model=MessageResponse)
async def run_digest(
    sub_id: int,
    db: AsyncSession = Depends(get_db),
    mode: str = "daily",
):
    sub = await db.get(Subscription, sub_id)
    if not sub:
        raise HTTPException(404, "订阅不存在")

    run_kwargs = {
        "mode": mode,
        "subscription_id": sub_id,
        "keywords": sub.keywords,
        "arxiv_category": sub.arxiv_category,
        "max_results": 20,
        "generate_briefs": True,
        "use_library_recommend": True,
    }
    tracker_run, task, reused = await get_or_create_tracker_run(db, **run_kwargs)
    payload = {
        **(task.input_payload or run_kwargs),
        "tracker_run_id": tracker_run.id,
        "topic_key": tracker_run.topic_key,
        "run_date": tracker_run.run_date,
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
        },
    )
