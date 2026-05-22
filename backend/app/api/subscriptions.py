from fastapi import APIRouter, BackgroundTasks, Depends, HTTPException
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.tracker import _run_bg
from app.core.database import get_db
from app.models.entities import AgentTask, Subscription, TaskStatus
from app.schemas.common import MessageResponse, SubscriptionCreate, SubscriptionOut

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
    background_tasks: BackgroundTasks,
    db: AsyncSession = Depends(get_db),
    mode: str = "daily",
):
    sub = await db.get(Subscription, sub_id)
    if not sub:
        raise HTTPException(404, "订阅不存在")
    task = AgentTask(
        task_type=f"tracker_{mode}",
        status=TaskStatus.pending,
        input_payload={"subscription_id": sub_id, "mode": mode},
    )
    db.add(task)
    await db.commit()
    await db.refresh(task)
    payload = {
        "mode": mode,
        "subscription_id": sub_id,
        "keywords": sub.keywords,
        "arxiv_category": sub.arxiv_category,
        "max_results": 20,
        "generate_briefs": True,
        "use_library_recommend": True,
    }
    from app.services.tracker_service import run_tracker_workflow

    try:
        await run_tracker_workflow(db, task, **payload)
    except Exception as e:
        await db.refresh(task)
        err = task.error_message or str(e)
        if "no such column" in err.lower() or "no such table" in err.lower():
            err = (
                f"{err} — 请完全退出应用后重新启动 start_app.bat（将自动升级数据库）"
            )
        if task.status == TaskStatus.failed:
            raise HTTPException(500, err) from e
        background_tasks.add_task(_run_bg, task.id, payload)
        return MessageResponse(
            message=f"TrackerAgent 后台执行中（模式: {mode}），请稍后在右侧或任务轨迹查看",
            task_id=task.id,
        )
    return MessageResponse(
        message=f"TrackerAgent 已完成（模式: {mode}）",
        task_id=task.id,
    )
