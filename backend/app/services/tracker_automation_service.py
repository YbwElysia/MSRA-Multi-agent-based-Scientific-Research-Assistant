from __future__ import annotations

import asyncio
from datetime import datetime, timedelta

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.database import async_session
from app.models.entities import AgentTask, Subscription, TaskStatus, TrackerAutomation, TrackerAutomationRun
from app.services.subscription_strategy import subscription_search_query
from app.services.tracker_service import (
    clamp_tracking_limit,
    get_or_create_tracker_run,
    normalize_tracker_mode,
    run_tracker_workflow,
)

MAX_SLEEP_SECONDS = 2 * 60 * 60


def _parse_run_time(value: str | None) -> tuple[int, int]:
    try:
        hour, minute = (value or "09:00").split(":", 1)
        return max(0, min(int(hour), 23)), max(0, min(int(minute), 59))
    except Exception:
        return 9, 0


def compute_next_run_at(mode: str, run_time: str, weekday: int | None = None, now: datetime | None = None) -> datetime:
    current = now or datetime.now()
    hour, minute = _parse_run_time(run_time)
    normalized_mode = normalize_tracker_mode(mode)
    if normalized_mode == "weekly":
        target_weekday = max(1, min(int(weekday or 1), 7))
        days_ahead = (target_weekday - current.isoweekday()) % 7
        candidate = (current + timedelta(days=days_ahead)).replace(
            hour=hour, minute=minute, second=0, microsecond=0
        )
        if candidate <= current:
            candidate += timedelta(days=7)
        return candidate

    candidate = current.replace(hour=hour, minute=minute, second=0, microsecond=0)
    if candidate <= current:
        candidate += timedelta(days=1)
    return candidate


async def ensure_default_automations(db: AsyncSession) -> None:
    existing = await db.execute(select(TrackerAutomation.mode))
    modes = set(existing.scalars().all())
    defaults = [
        ("daily", "自动日报", "09:00", None),
        ("weekly", "自动周报", "09:30", 1),
    ]
    changed = False
    for mode, name, run_time, weekday in defaults:
        if mode in modes:
            continue
        db.add(
            TrackerAutomation(
                name=name,
                mode=mode,
                is_enabled=False,
                subscription_ids=[],
                run_time=run_time,
                weekday=weekday,
                next_run_at=None,
            )
        )
        changed = True
    if changed:
        await db.commit()


def _limits_for_mode(sub: Subscription, mode: str) -> tuple[int, int]:
    if mode in ("weekly", "trends"):
        fetch_limit = clamp_tracking_limit(sub.weekly_fetch_limit)
        return fetch_limit, min(clamp_tracking_limit(sub.weekly_brief_limit), fetch_limit)
    fetch_limit = clamp_tracking_limit(sub.daily_fetch_limit)
    return fetch_limit, min(clamp_tracking_limit(sub.daily_brief_limit), fetch_limit)


async def _run_for_subscription(db: AsyncSession, automation: TrackerAutomation, sub_id: int) -> dict:
    sub = await db.get(Subscription, sub_id)
    if not sub or sub.deleted_at:
        return {"subscription_id": sub_id, "status": "failed", "error": "订阅不存在"}

    fetch_limit, brief_limit = _limits_for_mode(sub, automation.mode)
    run_kwargs = {
        "mode": automation.mode,
        "subscription_id": sub.id,
        "keywords": subscription_search_query(sub),
        "arxiv_category": sub.arxiv_category,
        "max_results": fetch_limit,
        "brief_limit": brief_limit,
        "generate_briefs": True,
        "use_library_recommend": True,
        "trigger_type": "automation",
    }
    tracker_run, task, reused = await get_or_create_tracker_run(db, **run_kwargs)
    payload = {
        **(task.input_payload or run_kwargs),
        "tracker_run_id": tracker_run.id,
        "topic_key": tracker_run.topic_key,
        "run_date": tracker_run.run_date,
        "period_key": tracker_run.period_key,
    }
    if not reused:
        await run_tracker_workflow(db, task, **payload)
        await db.refresh(task)
        await db.refresh(tracker_run)
    return {
        "subscription_id": sub.id,
        "subscription_name": sub.name,
        "status": task.status.value,
        "reused": reused,
        "task_id": task.id,
        "tracker_run_id": tracker_run.id,
        "digest_id": tracker_run.digest_id,
    }


async def execute_automation(db: AsyncSession, automation: TrackerAutomation, scheduled_for: datetime) -> None:
    run = TrackerAutomationRun(
        automation_id=automation.id,
        mode=automation.mode,
        scheduled_for=scheduled_for,
        status=TaskStatus.running,
        started_at=datetime.now(),
        summary={"items": []},
    )
    db.add(run)
    automation.next_run_at = compute_next_run_at(
        automation.mode,
        automation.run_time,
        automation.weekday,
        now=max(datetime.now(), scheduled_for + timedelta(seconds=1)),
    )
    await db.commit()
    await db.refresh(run)

    items = []
    for sub_id in (automation.subscription_ids or [])[:5]:
        try:
            items.append(await _run_for_subscription(db, automation, int(sub_id)))
        except Exception as exc:
            items.append({"subscription_id": sub_id, "status": "failed", "error": str(exc)})

    failed = [item for item in items if item.get("status") == "failed"]
    run.summary = {"items": items}
    run.status = TaskStatus.failed if failed else TaskStatus.completed
    run.error_message = "; ".join(item.get("error", "") for item in failed if item.get("error")) or None
    run.finished_at = datetime.now()
    automation.last_run_at = run.finished_at
    await db.commit()


async def execute_due_automations() -> None:
    now = datetime.now()
    async with async_session() as db:
        await ensure_default_automations(db)
        result = await db.execute(
            select(TrackerAutomation).where(
                TrackerAutomation.is_enabled == True,  # noqa: E712
                TrackerAutomation.next_run_at.is_not(None),
                TrackerAutomation.next_run_at <= now,
            )
        )
        for automation in result.scalars().all():
            if not automation.subscription_ids:
                automation.next_run_at = compute_next_run_at(
                    automation.mode, automation.run_time, automation.weekday, now=now + timedelta(seconds=1)
                )
                continue
            await execute_automation(db, automation, automation.next_run_at or now)
        await db.commit()


async def seconds_until_next_check() -> float:
    now = datetime.now()
    async with async_session() as db:
        await ensure_default_automations(db)
        result = await db.execute(
            select(TrackerAutomation.next_run_at)
            .where(
                TrackerAutomation.is_enabled == True,  # noqa: E712
                TrackerAutomation.next_run_at.is_not(None),
            )
            .order_by(TrackerAutomation.next_run_at.asc())
            .limit(1)
        )
        next_run_at = result.scalar_one_or_none()
    if not next_run_at:
        return MAX_SLEEP_SECONDS
    return max(0.0, min((next_run_at - now).total_seconds(), MAX_SLEEP_SECONDS))


async def scheduler_loop() -> None:
    while True:
        try:
            await execute_due_automations()
            await asyncio.sleep(await seconds_until_next_check())
        except asyncio.CancelledError:
            raise
        except Exception:
            await asyncio.sleep(MAX_SLEEP_SECONDS)


def start_tracker_automation_scheduler() -> asyncio.Task:
    return asyncio.create_task(scheduler_loop())
