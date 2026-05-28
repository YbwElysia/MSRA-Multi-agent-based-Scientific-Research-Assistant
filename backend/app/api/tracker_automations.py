from datetime import datetime

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field, field_validator
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.database import get_db
from app.models.entities import TrackerAutomation, TrackerAutomationRun
from app.services.tracker_automation_service import compute_next_run_at, ensure_default_automations
from app.services.tracker_service import normalize_tracker_mode

router = APIRouter()


class TrackerAutomationUpdate(BaseModel):
    is_enabled: bool = False
    subscription_ids: list[int] = Field(default_factory=list, max_length=5)
    run_time: str = "09:00"
    weekday: int | None = None

    @field_validator("run_time")
    @classmethod
    def validate_run_time(cls, value: str) -> str:
        parts = (value or "").split(":")
        if len(parts) != 2:
            raise ValueError("执行时间格式应为 HH:mm")
        hour, minute = int(parts[0]), int(parts[1])
        if hour < 0 or hour > 23 or minute < 0 or minute > 59:
            raise ValueError("执行时间格式应为 HH:mm")
        return f"{hour:02d}:{minute:02d}"


def _automation_out(item: TrackerAutomation) -> dict:
    return {
        "id": item.id,
        "name": item.name,
        "mode": item.mode,
        "is_enabled": item.is_enabled,
        "subscription_ids": item.subscription_ids or [],
        "run_time": item.run_time,
        "weekday": item.weekday,
        "last_run_at": item.last_run_at,
        "next_run_at": item.next_run_at,
        "created_at": item.created_at,
        "updated_at": item.updated_at,
    }


def _run_out(item: TrackerAutomationRun) -> dict:
    return {
        "id": item.id,
        "automation_id": item.automation_id,
        "mode": item.mode,
        "scheduled_for": item.scheduled_for,
        "status": item.status.value,
        "started_at": item.started_at,
        "finished_at": item.finished_at,
        "summary": item.summary,
        "error_message": item.error_message,
        "created_at": item.created_at,
    }


@router.get("")
async def list_automations(db: AsyncSession = Depends(get_db)):
    await ensure_default_automations(db)
    result = await db.execute(select(TrackerAutomation).order_by(TrackerAutomation.id.asc()))
    return [_automation_out(item) for item in result.scalars().all()]


@router.put("/{mode}")
async def update_automation(
    mode: str,
    body: TrackerAutomationUpdate,
    db: AsyncSession = Depends(get_db),
):
    normalized_mode = normalize_tracker_mode(mode)
    if normalized_mode not in {"daily", "weekly"}:
        raise HTTPException(400, "自动化暂只支持 daily 和 weekly")
    await ensure_default_automations(db)
    result = await db.execute(select(TrackerAutomation).where(TrackerAutomation.mode == normalized_mode))
    automation = result.scalar_one_or_none()
    if not automation:
        automation = TrackerAutomation(name="自动日报" if normalized_mode == "daily" else "自动周报", mode=normalized_mode)
        db.add(automation)
        await db.flush()

    automation.is_enabled = body.is_enabled
    automation.subscription_ids = body.subscription_ids[:5]
    automation.run_time = body.run_time
    automation.weekday = body.weekday if normalized_mode == "weekly" else None
    automation.next_run_at = (
        compute_next_run_at(normalized_mode, automation.run_time, automation.weekday, now=datetime.now())
        if automation.is_enabled and automation.subscription_ids
        else None
    )
    await db.commit()
    await db.refresh(automation)
    return _automation_out(automation)


@router.get("/runs")
async def list_automation_runs(limit: int = 20, db: AsyncSession = Depends(get_db)):
    result = await db.execute(
        select(TrackerAutomationRun)
        .order_by(TrackerAutomationRun.created_at.desc())
        .limit(max(1, min(limit, 100)))
    )
    return [_run_out(item) for item in result.scalars().all()]
