"""TrackerAgent 编排 — 按工具链执行前沿跟踪四类能力。"""

from __future__ import annotations

from sqlalchemy import select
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
from app.models.entities import AgentTask, Digest, Paper, Subscription, TaskStatus, TrackedPaper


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


async def run_tracker_workflow(
    db: AsyncSession,
    task: AgentTask,
    *,
    mode: str = "daily",
    subscription_id: int | None = None,
    keywords: str | None = None,
    arxiv_category: str | None = None,
    max_results: int = 20,
    generate_briefs: bool = True,
    use_library_recommend: bool = True,
) -> dict:
    """
    mode: daily | weekly | trends | fetch_only | recommend
    """
    task.status = TaskStatus.running
    await db.commit()
    logger = TraceLogger(db, task.id)

    sub: Subscription | None = None
    if subscription_id:
        sub = await db.get(Subscription, subscription_id)
        if not sub:
            raise ValueError("订阅不存在")
        keywords = sub.keywords
        arxiv_category = sub.arxiv_category

    kw = keywords or "machine learning"
    seen = set(sub.seen_arxiv_ids or []) if sub else set()
    lib, lib_arxiv = await _get_library_context(db)

    try:
        # --- Tool 1: arxiv_daily_fetch ---
        papers, m1 = tool_arxiv_daily_fetch(kw, arxiv_category, max_results)
        await _log(logger, "call_tool:arxiv_daily_fetch", m1, f"拉取 arXiv 最新论文，关键词: {kw}")

        # --- Tool 2: papers_dedupe ---
        papers, m2 = tool_papers_dedupe(papers, seen, lib_arxiv)
        await _log(logger, "call_tool:papers_dedupe", m2)

        # --- Tool 3: library_recommend (可选) ---
        if use_library_recommend and mode in ("daily", "weekly", "recommend"):
            papers, m3 = await tool_library_recommend(papers, lib, top_k=15)
            await _log(logger, "call_tool:library_recommend", m3, "基于文献库个性化筛选")

        # --- Tool 4: papers_rank_cluster ---
        papers, m4 = await tool_papers_rank_cluster(papers, kw)
        await _log(logger, "call_tool:papers_rank_cluster", m4)

        # --- Tool 5: paper_brief_generate ---
        if generate_briefs:
            for i, p in enumerate(papers[:12]):
                brief, mb = await tool_paper_brief_generate(p)
                p["brief_markdown"] = brief
                if i == 0:
                    await _log(logger, "call_tool:paper_brief_generate", {**mb, "batch": f"1/{min(12, len(papers))}"})
            if len(papers) > 1:
                await _log(
                    logger,
                    "call_tool:paper_brief_generate",
                    {"tool": "paper_brief_generate", "completed": min(12, len(papers))},
                )

        # 持久化跟踪记录
        saved = await _save_tracked(db, subscription_id, papers)
        new_seen = list(seen | {p["arxiv_id"] for p in papers})
        if sub:
            sub.seen_arxiv_ids = new_seen

        digest_type = "daily" if mode in ("daily", "fetch_only", "recommend") else mode
        if mode == "trends":
            digest_type = "trends"
        elif mode == "weekly":
            digest_type = "weekly"

        digest_md = ""
        digest_id = None
        if mode != "fetch_only":
            digest_md, m5 = await tool_digest_compose(
                papers,
                digest_type,
                sub.name if sub else kw,
                kw,
            )
            await _log(logger, "call_tool:digest_compose", m5)

            digest = Digest(
                digest_type=digest_type,
                title=f"{'日报' if digest_type == 'daily' else '周报' if digest_type == 'weekly' else '热点'} — {sub.name if sub else kw}",
                content_markdown=digest_md,
                paper_ids=[p["arxiv_id"] for p in papers],
                subscription_id=subscription_id,
                meta={
                    "topics": m4.get("topic_distribution"),
                    "tools_used": [
                        "arxiv_daily_fetch",
                        "papers_dedupe",
                        "library_recommend",
                        "papers_rank_cluster",
                        "paper_brief_generate",
                        "digest_compose",
                    ],
                },
            )
            db.add(digest)
            await db.flush()
            digest_id = digest.id

        task.status = TaskStatus.completed
        task.result = {
            "mode": mode,
            "papers": papers,
            "digest": digest_md,
            "digest_id": digest_id,
            "tracked_count": len(saved),
            "tools": ["arxiv_daily_fetch", "papers_dedupe", "library_recommend", "papers_rank_cluster", "paper_brief_generate", "digest_compose"],
        }
        await db.commit()
        return task.result

    except Exception as e:
        task.status = TaskStatus.failed
        task.error_message = str(e)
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
