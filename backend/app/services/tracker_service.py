"""TrackerAgent 编排 — 按工具链执行前沿跟踪四类能力。"""

from __future__ import annotations

import asyncio
import hashlib
from datetime import date, datetime, timedelta

from sqlalchemy import or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.agents.trace_logger import TraceLogger
from app.agents.tracker_tools import (
    tool_arxiv_daily_fetch,
    tool_digest_compose,
    tool_library_recommend,
    tool_paper_brief_generate,
    tool_papers_dedupe,
    tool_papers_rank_cluster,
)
from app.models.entities import AgentTask, Digest, Paper, Subscription, TaskStatus, TrackedPaper, TrackerRun
from app.services.subscription_strategy import subscription_search_query


BRIEF_LIMIT_BY_MODE = {
    "daily": 5,
    "recommend": 5,
    "weekly": 5,
    "trends": 5,
}

MIN_REPORT_PAPERS_BY_MODE = {
    "daily": 5,
    "weekly": 5,
    "trends": 5,
    "recommend": 5,
}

TRACKING_LIMIT_MIN = 5
TRACKING_LIMIT_MAX = 10


def clamp_tracking_limit(value: int | None, default: int = TRACKING_LIMIT_MIN) -> int:
    raw = default if value is None else value
    return max(TRACKING_LIMIT_MIN, min(int(raw), TRACKING_LIMIT_MAX))


def current_tracker_period(mode: str, today: date | None = None) -> tuple[date, str]:
    current = today or date.today()
    normalized_mode = normalize_tracker_mode(mode)
    if normalized_mode == "weekly":
        iso_year, iso_week, iso_weekday = current.isocalendar()
        period_start = current - timedelta(days=iso_weekday - 1)
        return period_start, f"{iso_year}-W{iso_week:02d}"
    return current, current.isoformat()


def tracker_run_date(mode: str = "daily") -> date:
    run_date, _ = current_tracker_period(mode)
    return run_date


def normalize_tracker_mode(mode: str) -> str:
    allowed = {"daily", "weekly", "trends", "fetch_only", "recommend"}
    value = (mode or "daily").strip().lower()
    if value not in allowed:
        raise ValueError(f"Unsupported tracker mode: {mode}")
    return value


def digest_type_for_mode(mode: str) -> str:
    if mode in ("daily", "fetch_only", "recommend"):
        return "daily"
    return mode


def make_tracker_topic_key(
    subscription_id: int | None,
    keywords: str | None,
    arxiv_category: str | None,
) -> str:
    if subscription_id:
        return f"sub:{subscription_id}"
    normalized_keywords = " ".join((keywords or "").lower().replace(",", " ").split())
    normalized_category = (arxiv_category or "").strip().lower()
    raw = f"{normalized_keywords}|{normalized_category}"
    digest = hashlib.sha256(raw.encode("utf-8")).hexdigest()[:24]
    return f"kw:{digest}"


async def get_or_create_tracker_run(
    db: AsyncSession,
    *,
    mode: str,
    subscription_id: int | None = None,
    keywords: str | None = None,
    arxiv_category: str | None = None,
    max_results: int = 5,
    brief_limit: int | None = None,
    generate_briefs: bool = True,
    use_library_recommend: bool = True,
    trigger_type: str = "manual",
    force_refresh: bool = False,
) -> tuple[TrackerRun, AgentTask, bool]:
    mode = normalize_tracker_mode(mode)
    max_results = clamp_tracking_limit(max_results)
    if brief_limit is not None:
        brief_limit = min(clamp_tracking_limit(brief_limit), max_results)
    run_date, period_key = current_tracker_period(mode)
    topic_key = make_tracker_topic_key(subscription_id, keywords, arxiv_category)
    payload = {
        "mode": mode,
        "subscription_id": subscription_id,
        "keywords": keywords,
        "arxiv_category": arxiv_category,
        "max_results": max_results,
        "brief_limit": brief_limit,
        "generate_briefs": generate_briefs,
        "use_library_recommend": use_library_recommend,
        "trigger_type": trigger_type,
        "force_refresh": force_refresh,
        "topic_key": topic_key,
        "run_date": run_date.isoformat(),
        "period_key": period_key,
    }
    legacy_period_filter = TrackerRun.run_date == run_date
    if mode == "weekly":
        legacy_period_filter = TrackerRun.run_date.between(run_date, run_date + timedelta(days=6))

    tracker_run = None
    if not force_refresh:
        existing = await db.execute(
            select(TrackerRun)
            .where(
                TrackerRun.topic_key == topic_key,
                TrackerRun.mode == mode,
                or_(
                    TrackerRun.period_key == period_key,
                    (TrackerRun.period_key.is_(None) & legacy_period_filter),
                ),
            )
            .order_by(TrackerRun.created_at.desc())
            .limit(1)
        )
        tracker_run = existing.scalar_one_or_none()
    if tracker_run:
        tracker_run.period_key = tracker_run.period_key or period_key
        if tracker_run.status == TaskStatus.failed:
            task = AgentTask(
                task_type=f"tracker_{mode}",
                status=TaskStatus.pending,
                input_payload=payload,
            )
            db.add(task)
            await db.flush()
            tracker_run.task_id = task.id
            tracker_run.status = TaskStatus.pending
            tracker_run.digest_id = None
            tracker_run.input_payload = payload
            tracker_run.error_message = None
            tracker_run.trigger_type = trigger_type
            tracker_run.started_at = None
            tracker_run.finished_at = None
            await db.commit()
            await db.refresh(tracker_run)
            await db.refresh(task)
            return tracker_run, task, False

        task = await db.get(AgentTask, tracker_run.task_id) if tracker_run.task_id else None
        if task:
            return tracker_run, task, True

        task = AgentTask(
            task_type=f"tracker_{mode}",
            status=tracker_run.status,
            input_payload=payload,
        )
        db.add(task)
        await db.flush()
        tracker_run.task_id = task.id
        tracker_run.input_payload = payload
        tracker_run.trigger_type = tracker_run.trigger_type or trigger_type
        await db.commit()
        await db.refresh(tracker_run)
        await db.refresh(task)
        return tracker_run, task, True

    task = AgentTask(
        task_type=f"tracker_{mode}",
        status=TaskStatus.pending,
        input_payload=payload,
    )
    db.add(task)
    await db.flush()

    tracker_run = TrackerRun(
        topic_key=topic_key,
        mode=mode,
        run_date=run_date,
        period_key=period_key,
        status=TaskStatus.pending,
        task_id=task.id,
        subscription_id=subscription_id,
        input_payload=payload,
        trigger_type=trigger_type,
    )
    db.add(tracker_run)
    await db.commit()
    await db.refresh(tracker_run)
    await db.refresh(task)
    return tracker_run, task, False


async def _log(logger: TraceLogger, action: str, tool_meta: dict, thought: str | None = None) -> None:
    await logger.log(
        "TrackerAgent",
        action,
        thought=thought,
        tool_calls=tool_meta,
        output_summary=str(tool_meta)[:800],
    )


async def _get_library_context(db: AsyncSession) -> tuple[list[dict], set[str]]:
    r = await db.execute(select(Paper).order_by(Paper.created_at.desc()).limit(50))
    papers = list(r.scalars().all())
    lib = [
        {
            "id": p.id,
            "title": p.title,
            "abstract": p.abstract or "",
            "arxiv_id": p.arxiv_id,
        }
        for p in papers
    ]
    arxiv_ids = {p.arxiv_id for p in papers if p.arxiv_id}
    return lib, arxiv_ids


async def _save_tracked(
    db: AsyncSession,
    subscription_id: int | None,
    papers: list[dict],
) -> list[TrackedPaper]:
    saved = []
    for p in papers:
        tp = TrackedPaper(
            subscription_id=subscription_id,
            arxiv_id=p["arxiv_id"],
            title=p.get("title", ""),
            authors=p.get("authors"),
            abstract=p.get("abstract"),
            published=p.get("published"),
            categories=p.get("categories"),
            topic_tags=p.get("topic_tags"),
            relevance_score=p.get("relevance_score"),
            brief_markdown=p.get("brief_markdown"),
            pdf_url=p.get("pdf_url"),
        )
        db.add(tp)
        saved.append(tp)
    await db.flush()
    return saved


async def _recent_tracked_paper_dicts(
    db: AsyncSession,
    subscription_id: int | None,
    *,
    limit: int,
) -> list[dict]:
    if not subscription_id:
        return []
    result = await db.execute(
        select(TrackedPaper)
        .where(TrackedPaper.subscription_id == subscription_id)
        .order_by(TrackedPaper.created_at.desc())
        .limit(limit)
    )
    return [
        {
            "arxiv_id": paper.arxiv_id,
            "title": paper.title,
            "authors": paper.authors,
            "abstract": paper.abstract,
            "published": paper.published,
            "categories": paper.categories or [],
            "topic_tags": paper.topic_tags or [],
            "relevance_score": paper.relevance_score,
            "brief_markdown": paper.brief_markdown,
            "pdf_url": paper.pdf_url,
        }
        for paper in result.scalars().all()
    ]


def _merge_papers_by_arxiv_id(*groups: list[dict], limit: int | None = None) -> list[dict]:
    merged: list[dict] = []
    seen: set[str] = set()
    for group in groups:
        for paper in group:
            arxiv_id = paper.get("arxiv_id")
            if not arxiv_id or arxiv_id in seen:
                continue
            seen.add(arxiv_id)
            merged.append(paper)
            if limit and len(merged) >= limit:
                return merged
    return merged


async def _history_context(
    db: AsyncSession,
    subscription_id: int | None,
    current_arxiv_ids: set[str],
    limit: int = 80,
) -> dict:
    if not subscription_id:
        return {}
    result = await db.execute(
        select(TrackedPaper)
        .where(TrackedPaper.subscription_id == subscription_id)
        .order_by(TrackedPaper.created_at.desc())
        .limit(limit)
    )
    history = [paper for paper in result.scalars().all() if paper.arxiv_id not in current_arxiv_ids]
    topic_counts: dict[str, int] = {}
    category_counts: dict[str, int] = {}
    for paper in history:
        for tag in paper.topic_tags or []:
            topic_counts[str(tag)] = topic_counts.get(str(tag), 0) + 1
        for category in paper.categories or []:
            category_counts[str(category)] = category_counts.get(str(category), 0) + 1
    top_topics = sorted(topic_counts.items(), key=lambda item: item[1], reverse=True)[:8]
    top_categories = sorted(category_counts.items(), key=lambda item: item[1], reverse=True)[:8]
    return {
        "recent_paper_count": len(history),
        "recent_topics": [{"topic": topic, "count": count} for topic, count in top_topics],
        "recent_categories": [{"category": category, "count": count} for category, count in top_categories],
        "note": "用于判断本次结果与近期方向的延续、变化和证据强弱。",
    }


def _digest_history_item(digest: Digest, *, content_limit: int = 2800) -> dict:
    content = digest.content_markdown or ""
    if len(content) > content_limit:
        content = content[:content_limit].rstrip() + "\n\n[内容已截断]"
    return {
        "period_key": digest.period_key or (digest.run_date.isoformat() if digest.run_date else None),
        "title": digest.title,
        "created_at": digest.created_at.isoformat() if digest.created_at else None,
        "content_markdown": content,
    }


async def _digest_report_history_context(
    db: AsyncSession,
    subscription_id: int | None,
    mode: str,
    run_date: str | date | None,
) -> dict:
    if not subscription_id or mode not in ("daily", "weekly"):
        return {}

    if isinstance(run_date, str):
        current_run_date = date.fromisoformat(run_date)
    elif isinstance(run_date, date):
        current_run_date = run_date
    else:
        current_run_date, _ = current_tracker_period(mode)

    if mode == "daily":
        result = await db.execute(
            select(Digest)
            .where(
                Digest.subscription_id == subscription_id,
                Digest.digest_type == "daily",
                Digest.run_date.is_not(None),
                Digest.run_date < current_run_date,
            )
            .order_by(Digest.run_date.desc(), Digest.created_at.desc())
            .limit(3)
        )
        daily_reports = [_digest_history_item(digest) for digest in result.scalars().all()]
        return {
            "mode": "daily",
            "daily_reports": daily_reports or "无",
            "weekly_reports": "无",
            "note": "日报生成时参考过去三次同订阅日报；没有历史报告时为“无”。",
        }

    previous_week_start = current_run_date - timedelta(days=7)
    previous_week_end = previous_week_start + timedelta(days=6)
    daily_result = await db.execute(
        select(Digest)
        .where(
            Digest.subscription_id == subscription_id,
            Digest.digest_type == "daily",
            Digest.run_date.is_not(None),
            Digest.run_date.between(previous_week_start, previous_week_end),
        )
        .order_by(Digest.run_date.asc(), Digest.created_at.asc())
    )
    weekly_result = await db.execute(
        select(Digest)
        .where(
            Digest.subscription_id == subscription_id,
            Digest.digest_type == "weekly",
            Digest.run_date.is_not(None),
            Digest.run_date.between(previous_week_start, previous_week_end),
        )
        .order_by(Digest.run_date.desc(), Digest.created_at.desc())
        .limit(1)
    )
    daily_reports = [_digest_history_item(digest, content_limit=1800) for digest in daily_result.scalars().all()]
    weekly_reports = [_digest_history_item(digest) for digest in weekly_result.scalars().all()]
    return {
        "mode": "weekly",
        "previous_week": {
            "start": previous_week_start.isoformat(),
            "end": previous_week_end.isoformat(),
        },
        "daily_reports": daily_reports or "无",
        "weekly_reports": weekly_reports or "无",
        "note": "周报生成时参考上周日报和上周周报；没有历史报告时为“无”。",
    }


def _top_categories(papers: list[dict], limit: int = 5) -> list[dict]:
    counts: dict[str, int] = {}
    for paper in papers:
        for category in paper.get("categories") or []:
            counts[category] = counts.get(category, 0) + 1
    return [
        {"category": category, "count": count}
        for category, count in sorted(counts.items(), key=lambda item: item[1], reverse=True)[:limit]
    ]


def _fetch_quality_message(
    *,
    fetched_count: int,
    deduped_count: int,
    tracked_count: int,
    top_categories: list[dict],
) -> str:
    duplicate_count = max(fetched_count - deduped_count, 0)
    category_text = "、".join(f"{item['category']}({item['count']})" for item in top_categories) or "暂无"
    if tracked_count:
        base = f"本次新增 {tracked_count} 篇论文，主要分类：{category_text}。"
    else:
        base = "本次没有新增论文，可能是 arXiv 暂无新结果或已被去重。"

    if fetched_count and duplicate_count / max(fetched_count, 1) >= 0.7:
        return f"{base} 去重率较高，说明该订阅近期重复结果较多，可以考虑微调研究方向。"
    if fetched_count and tracked_count <= 1:
        return f"{base} 新增较少，说明该方向今天更新不多，或关键词较窄。"
    return f"{base} 采集质量正常，可继续生成日报或导入重点论文。"


def _traceability_markdown(
    *,
    fetched_count: int,
    deduped_count: int,
    report_count: int,
    brief_count: int,
    tools_used: list[str],
) -> str:
    return (
        "\n\n## 本报告生成依据\n"
        f"- arXiv 拉取：{fetched_count} 篇\n"
        f"- 去重后：{deduped_count} 篇\n"
        f"- 纳入报告：{report_count} 篇\n"
        f"- 生成简报：{brief_count} 篇\n"
        "- 排序依据：订阅方向、文献库相关性、主题归类结果与论文摘要。"
    )


async def run_tracker_workflow(
    db: AsyncSession,
    task: AgentTask,
    *,
    mode: str = "daily",
    tracker_run_id: int | None = None,
    topic_key: str | None = None,
    run_date: str | date | None = None,
    period_key: str | None = None,
    subscription_id: int | None = None,
    keywords: str | None = None,
    arxiv_category: str | None = None,
    max_results: int = 5,
    brief_limit: int | None = None,
    generate_briefs: bool = True,
    use_library_recommend: bool = True,
    trigger_type: str = "manual",
    force_refresh: bool = False,
) -> dict:
    """
    mode: daily | weekly | trends | fetch_only | recommend
    """
    task_id = task.id
    mode = normalize_tracker_mode(mode)
    max_results = clamp_tracking_limit(max_results)
    if brief_limit is not None:
        brief_limit = min(clamp_tracking_limit(brief_limit), max_results)
    tracker_run = await db.get(TrackerRun, tracker_run_id) if tracker_run_id else None
    run_period_key = period_key or (tracker_run.period_key if tracker_run else None)
    if not run_period_key:
        _, run_period_key = current_tracker_period(mode)
    if tracker_run:
        tracker_run.period_key = tracker_run.period_key or run_period_key
        tracker_run.status = TaskStatus.running
        tracker_run.error_message = None
        tracker_run.trigger_type = tracker_run.trigger_type or trigger_type
        tracker_run.started_at = tracker_run.started_at or datetime.now()
        tracker_run.finished_at = None
    task.status = TaskStatus.running
    task.error_message = None
    await db.commit()
    logger = TraceLogger(db, task.id)

    sub: Subscription | None = None
    if subscription_id:
        sub = await db.get(Subscription, subscription_id)
        if not sub or sub.deleted_at:
            task.status = TaskStatus.failed
            if tracker_run:
                tracker_run.status = TaskStatus.failed
            await db.commit()
            raise ValueError("订阅不存在")
        keywords = subscription_search_query(sub)
        arxiv_category = sub.arxiv_category

    kw = keywords or "machine learning"
    seen = set(sub.seen_arxiv_ids or []) if sub else set()
    lib, lib_arxiv = await _get_library_context(db)

    try:
        tools_used = []
        # --- Tool 1: arxiv_daily_fetch ---
        papers, m1 = await asyncio.to_thread(tool_arxiv_daily_fetch, kw, arxiv_category, max_results, mode)
        fetched_count = len(papers)
        await _log(logger, "call_tool:arxiv_daily_fetch", m1, f"拉取 arXiv 最新论文，关键词: {kw}")

        tools_used.append("arxiv_daily_fetch")

        # --- Tool 2: papers_dedupe ---
        dedupe_seen = seen if mode in ("daily", "fetch_only", "recommend") else set()
        papers, m2 = tool_papers_dedupe(papers, dedupe_seen, lib_arxiv)
        if mode in ("weekly", "trends"):
            history_limit = max(max_results, MIN_REPORT_PAPERS_BY_MODE.get(mode, 5) * 2)
            history_papers = await _recent_tracked_paper_dicts(db, subscription_id, limit=history_limit)
            papers = _merge_papers_by_arxiv_id(papers, history_papers, limit=max_results)
            m2 = {
                **m2,
                "subscription_seen_filter": False,
                "merged_recent_tracked": len(history_papers),
                "after_merge": len(papers),
            }
        deduped_count = len(papers)
        await _log(logger, "call_tool:papers_dedupe", m2)
        tools_used.append("papers_dedupe")

        if mode == "fetch_only":
            saved = await _save_tracked(db, subscription_id, papers)
            new_seen = list(seen | {p["arxiv_id"] for p in papers})
            if sub:
                sub.seen_arxiv_ids = new_seen

            task.status = TaskStatus.completed
            if tracker_run:
                tracker_run.status = TaskStatus.completed
                tracker_run.error_message = None
                tracker_run.finished_at = datetime.now()
            top_categories = _top_categories(papers)
            fetch_summary = {
                "fetched_count": fetched_count,
                "deduped_count": deduped_count,
                "duplicate_count": max(fetched_count - deduped_count, 0),
                "tracked_count": len(saved),
                "top_categories": top_categories,
                "arxiv_fetch": m1,
                "partial": bool(m1.get("partial")),
                "partial_reason": m1.get("partial_reason"),
                "message": _fetch_quality_message(
                    fetched_count=fetched_count,
                    deduped_count=deduped_count,
                    tracked_count=len(saved),
                    top_categories=top_categories,
                ),
            }
            task.result = {
                "mode": mode,
                "papers": papers,
                "digest": "",
                "digest_id": None,
                "tracker_run_id": tracker_run.id if tracker_run else None,
                "topic_key": topic_key or (tracker_run.topic_key if tracker_run else None),
                "run_date": (run_date.isoformat() if isinstance(run_date, date) else run_date)
                or (tracker_run.run_date.isoformat() if tracker_run else None),
                "period_key": run_period_key,
                "tracked_count": len(saved),
                **fetch_summary,
                "summary": fetch_summary,
                "tools": tools_used,
            }
            await db.commit()
            return task.result

        # --- Tool 3: library_recommend (可选) ---
        min_report_papers = MIN_REPORT_PAPERS_BY_MODE.get(mode, 5)
        if deduped_count < min_report_papers:
            error_message = (
                f"{mode} 结果不足：目标拉取 {max_results} 篇，实际拉取 {fetched_count} 篇，"
                f"去重后 {deduped_count} 篇，低于最低生成阈值 {min_report_papers} 篇。"
                "请稍后重试或调整订阅检索短语。"
            )
            task.result = {
                "mode": mode,
                "papers": papers,
                "digest": "",
                "digest_id": None,
                "tracker_run_id": tracker_run.id if tracker_run else None,
                "topic_key": topic_key or (tracker_run.topic_key if tracker_run else None),
                "run_date": (run_date.isoformat() if isinstance(run_date, date) else run_date)
                or (tracker_run.run_date.isoformat() if tracker_run else None),
                "period_key": run_period_key,
                "tracked_count": 0,
                "fetched_count": fetched_count,
                "deduped_count": deduped_count,
                "summary": {
                    "fetched_count": fetched_count,
                    "deduped_count": deduped_count,
                    "tracked_count": 0,
                    "arxiv_fetch": m1,
                    "partial": True,
                    "partial_reason": error_message,
                },
                "tools": tools_used,
            }
            raise ValueError(error_message)

        if use_library_recommend and mode in ("daily", "weekly", "recommend"):
            papers, m3 = await tool_library_recommend(papers, lib, top_k=max_results)
            tools_used.append("library_recommend")
            await _log(logger, "call_tool:library_recommend", m3, "基于文献库个性化筛选")

        # --- Tool 4: papers_rank_cluster ---
        papers, m4 = await tool_papers_rank_cluster(papers, kw)
        tools_used.append("papers_rank_cluster")
        await _log(logger, "call_tool:papers_rank_cluster", m4)

        # --- Tool 5: paper_brief_generate ---
        effective_brief_limit = BRIEF_LIMIT_BY_MODE.get(mode, 0) if brief_limit is None else brief_limit
        effective_brief_limit = min(clamp_tracking_limit(effective_brief_limit), max_results)
        generated_brief_count = 0
        if generate_briefs and effective_brief_limit > 0:
            batch_size = min(effective_brief_limit, len(papers))
            for i, p in enumerate(papers[:effective_brief_limit]):
                brief, mb = await tool_paper_brief_generate(p)
                p["brief_markdown"] = brief
                generated_brief_count += 1
                if i == 0:
                    await _log(logger, "call_tool:paper_brief_generate", {**mb, "batch": f"1/{batch_size}"})
            if len(papers) > 1:
                await _log(
                    logger,
                    "call_tool:paper_brief_generate",
                    {"tool": "paper_brief_generate", "completed": batch_size},
                )
            if batch_size:
                tools_used.append("paper_brief_generate")

        # 持久化跟踪记录
        existing_tracked_ids = {
            paper["arxiv_id"]
            for paper in await _recent_tracked_paper_dicts(db, subscription_id, limit=300)
            if paper.get("arxiv_id")
        }
        papers_to_save = [p for p in papers if p.get("arxiv_id") and p["arxiv_id"] not in existing_tracked_ids]
        saved = await _save_tracked(db, subscription_id, papers_to_save)
        if sub and mode in ("daily", "fetch_only", "recommend"):
            sub.seen_arxiv_ids = list(seen | {p["arxiv_id"] for p in papers if p.get("arxiv_id")})

        digest_type = digest_type_for_mode(mode)

        digest_md = ""
        digest_id = None
        if mode != "fetch_only":
            history_context = await _history_context(
                db,
                subscription_id,
                {p["arxiv_id"] for p in papers if p.get("arxiv_id")},
            )
            report_history_context = await _digest_report_history_context(
                db,
                subscription_id,
                mode,
                run_date or (tracker_run.run_date if tracker_run else None),
            )
            history_context = {
                **history_context,
                "report_history": report_history_context or "无",
            }
            digest_md, m5 = await tool_digest_compose(
                papers,
                digest_type,
                sub.name if sub else kw,
                kw,
                history_context=history_context,
            )
            await _log(logger, "call_tool:digest_compose", m5)
            tools_used.append("digest_compose")
            digest_md = digest_md + _traceability_markdown(
                fetched_count=fetched_count,
                deduped_count=deduped_count,
                report_count=len(papers),
                brief_count=generated_brief_count,
                tools_used=tools_used,
            )

            digest = Digest(
                digest_type=digest_type,
                title=f"{'日报' if digest_type == 'daily' else '周报' if digest_type == 'weekly' else '热点'} — {sub.name if sub else kw}",
                content_markdown=digest_md,
                paper_ids=[p["arxiv_id"] for p in papers],
                subscription_id=subscription_id,
                task_id=task.id,
                topic_key=topic_key or (tracker_run.topic_key if tracker_run else None),
                run_date=run_date or (tracker_run.run_date if tracker_run else None),
                period_key=run_period_key,
                meta={
                    "topics": m4.get("topic_distribution"),
                    "tools_used": tools_used,
                    "report_history": report_history_context or "无",
                },
            )
            db.add(digest)
            await db.flush()
            digest_id = digest.id
            if tracker_run:
                tracker_run.digest_id = digest_id

        task.status = TaskStatus.completed
        if tracker_run:
            tracker_run.status = TaskStatus.completed
            tracker_run.error_message = None
            tracker_run.finished_at = datetime.now()
        task.result = {
            "mode": mode,
            "papers": papers,
            "digest": digest_md,
            "digest_id": digest_id,
            "tracker_run_id": tracker_run.id if tracker_run else None,
            "topic_key": topic_key or (tracker_run.topic_key if tracker_run else None),
            "run_date": (run_date.isoformat() if isinstance(run_date, date) else run_date)
            or (tracker_run.run_date.isoformat() if tracker_run else None),
            "period_key": run_period_key,
            "tracked_count": len(saved),
            "fetched_count": fetched_count,
            "deduped_count": len(papers),
            "summary": {
                "fetched_count": fetched_count,
                "deduped_count": len(papers),
                "tracked_count": len(saved),
                "arxiv_fetch": m1,
                "partial": bool(m1.get("partial")),
                "partial_reason": m1.get("partial_reason"),
            },
            "tools": tools_used,
        }
        await db.commit()
        return task.result

    except Exception as e:
        await db.rollback()
        failed_task = await db.get(AgentTask, task_id)
        failed_run = await db.get(TrackerRun, tracker_run_id) if tracker_run_id else None
        if failed_task:
            failed_task.status = TaskStatus.failed
            failed_task.error_message = str(e)
        if failed_run:
            failed_run.status = TaskStatus.failed
            failed_run.error_message = str(e)
            failed_run.finished_at = datetime.now()
        await db.commit()
        raise


async def list_tracked_feed(
    db: AsyncSession,
    subscription_id: int | None = None,
    limit: int = 50,
) -> list[TrackedPaper]:
    q = select(TrackedPaper).order_by(TrackedPaper.created_at.desc()).limit(limit)
    if subscription_id:
        q = q.where(TrackedPaper.subscription_id == subscription_id)
    r = await db.execute(q)
    return list(r.scalars().all())
