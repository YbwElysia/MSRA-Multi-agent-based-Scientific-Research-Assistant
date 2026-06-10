"""
专家 Agent 执行层 — Orchestrator 交接后真正调用各专家能力
ybw [2026-05-27]: 对接最新 tracker_service（TrackerRun + get_or_create_tracker_run）
"""

from __future__ import annotations

import re
from datetime import datetime

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.agents import builder_agent, librarian_agent, reader_agent
from app.agents.paper_resolve import resolve_paper_for_conversation
from app.models.entities import AgentTask, Artifact, Conversation, Digest, Paper, Subscription, TaskStatus
from app.services.pipeline import run_qa_task
from app.services.ppt_export import export_pptx
from app.services.subscription_strategy import subscription_search_query
from app.services.tracker_service import (
    clamp_tracking_limit,
    current_tracker_period,
    get_or_create_tracker_run,
    list_tracked_feed,
    normalize_tracker_mode,
    run_tracker_workflow,
)

AGENT_DISPLAY: dict[tuple[str, str], str] = {
    ("tracker", "daily"): "TrackerAgent",
    ("tracker", "weekly"): "TrackerAgent",
    ("tracker", "trends"): "TrackerAgent",
    ("tracker", "feed"): "TrackerAgent",
    ("tracker", "fetch_only"): "TrackerAgent",
    ("tracker", "recommend"): "TrackerAgent",
    ("reader", "understand"): "ReaderAgent",
    ("reader", "extract"): "ReaderAgent",
    ("reader", "rag"): "ReaderAgent",
    ("builder", "code"): "BuilderAgent",
    ("builder", "slides"): "BuilderAgent",
    ("librarian", "download"): "LibrarianAgent",
}

_ARXIV_RE = re.compile(r"(?:arxiv[:\s/]*)?(\d{4}\.\d{4,5})(?:v\d+)?", re.IGNORECASE)
_FRESH_RUN_RE = re.compile(r"(生成|更新|重新|拉取|刷新|跑一下|制作|编写|触发|再来)")
_SUB_QUERY_STOP_RE = re.compile(r"(今天|今日|日报|周报|热点|趋势|前沿|生成|给我|一份|报告|简报|分析|刷新|重新|拉取)")
_SUB_MATCH_THRESHOLD = 35
_TRACKER_TOPIC_PRESETS = [
    (re.compile(r"(大模型|LLM|large language model)", re.I), "大模型", "large language models, LLM"),
    (re.compile(r"(多模态|multimodal|vision language)", re.I), "多模态", "multimodal large language models, vision language models"),
    (re.compile(r"(智能体|agent|agents|multi-agent)", re.I), "智能体", "LLM agents, multi-agent systems"),
    (re.compile(r"(RAG|检索增强)", re.I), "RAG", "retrieval augmented generation, RAG"),
    (re.compile(r"(微调|finetun|LoRA|lora)", re.I), "微调", "language model fine tuning, LoRA"),
]


def display_name(intent: tuple[str, str]) -> str:
    return AGENT_DISPLAY.get(intent, "MainAgent")


def wants_fresh_run(message: str) -> bool:
    return bool(_FRESH_RUN_RE.search(message))


def extract_arxiv_id(message: str) -> str | None:
    m = _ARXIV_RE.search(message)
    return m.group(1) if m else None


async def _resolve_paper(
    db: AsyncSession,
    conv: Conversation,
    user_message: str,
) -> tuple[Paper | None, str | None]:
    """返回 (paper, error_message)。唯一匹配时会自动绑定 conv.paper_id。"""
    return await resolve_paper_for_conversation(db, conv, user_message)


async def _paper_body(paper: Paper | None, paper_text: str | None) -> str:
    if paper_text and paper_text.strip():
        return paper_text.strip()
    if paper and paper.parsed_markdown:
        return paper.parsed_markdown
    if paper and paper.abstract:
        return paper.abstract
    return ""


async def _latest_artifact(db: AsyncSession, paper_id: int, artifact_type: str) -> str:
    r = await db.execute(
        select(Artifact)
        .where(Artifact.paper_id == paper_id, Artifact.artifact_type == artifact_type)
        .order_by(Artifact.created_at.desc())
        .limit(1)
    )
    row = r.scalar_one_or_none()
    return row.content if row else ""


def _subscription_match_score(sub: Subscription, message: str) -> int:
    msg = _SUB_QUERY_STOP_RE.sub(" ", (message or "").lower())
    msg_tokens = {t for t in re.findall(r"[a-zA-Z0-9\u4e00-\u9fff]{2,}", msg) if t}
    if not msg_tokens:
        return 0

    fields = [
        (sub.name or "", 60),
        (sub.user_query or "", 45),
        (sub.keywords or "", 40),
        (sub.search_query or "", 25),
        (sub.arxiv_category_label or "", 15),
    ]
    score = 0
    for text, weight in fields:
        haystack = (text or "").lower()
        compact = re.sub(r"\s+", "", haystack)
        for token in msg_tokens:
            if token in haystack or token in compact:
                score += weight + min(len(token), 12)
    return score


def _tracker_topic_from_message(message: str) -> tuple[str, str]:
    text = (message or "").strip()
    for pattern, name, query in _TRACKER_TOPIC_PRESETS:
        if pattern.search(text):
            return name, query

    cleaned = _SUB_QUERY_STOP_RE.sub(" ", text)
    tokens = [t for t in re.findall(r"[A-Za-z][A-Za-z0-9_-]{1,40}|[\u4e00-\u9fff]{2,12}", cleaned) if t]
    topic = tokens[0] if tokens else "大模型"
    return topic, topic


async def _create_tracker_subscription(db: AsyncSession, message: str) -> Subscription:
    name, search_query = _tracker_topic_from_message(message)
    sub = Subscription(
        name=name,
        keywords=search_query,
        user_query=name,
        search_query=search_query,
        query_strategy={
            "status": "auto_created_from_chat",
            "intent": name,
            "include_terms": [x.strip() for x in search_query.split(",") if x.strip()],
            "arxiv_query": search_query,
        },
        arxiv_category="cs",
        arxiv_category_label="计算机科学(Computer Science)",
        is_active=True,
        daily_fetch_limit=5,
        daily_brief_limit=5,
        weekly_fetch_limit=5,
        weekly_brief_limit=5,
    )
    db.add(sub)
    await db.flush()
    return sub


async def _pick_subscription(db: AsyncSession, message: str) -> tuple[int | None, str, str | None, str]:
    r = await db.execute(
        select(Subscription)
        .where(
            Subscription.is_active.is_(True),
            Subscription.deleted_at.is_(None),
        )
        .order_by(Subscription.id)
    )
    subs = list(r.scalars().all())
    if not subs:
        s = await _create_tracker_subscription(db, message)
        return s.id, subscription_search_query(s), s.arxiv_category, s.name

    for s in subs:
        if s.name and s.name in message:
            return s.id, subscription_search_query(s), s.arxiv_category, s.name or s.user_query or "未命名订阅"

    ranked = sorted(((_subscription_match_score(s, message), s) for s in subs), key=lambda x: x[0], reverse=True)
    if ranked and ranked[0][0] >= _SUB_MATCH_THRESHOLD:
        s = ranked[0][1]
        return s.id, subscription_search_query(s), s.arxiv_category, s.name or s.user_query or "未命名订阅"

    s = await _create_tracker_subscription(db, message)
    return s.id, subscription_search_query(s), s.arxiv_category, s.name


async def _current_period_digest(
    db: AsyncSession,
    digest_type: str,
    subscription_id: int | None,
    period_key: str,
) -> Digest | None:
    q = (
        select(Digest)
        .where(
            Digest.digest_type == digest_type,
            Digest.period_key == period_key,
        )
        .order_by(Digest.created_at.desc())
        .limit(1)
    )
    if subscription_id is not None:
        q = q.where(Digest.subscription_id == subscription_id)
    else:
        q = q.where(Digest.subscription_id.is_(None))
    r = await db.execute(q)
    return r.scalar_one_or_none()


async def _tracker_limits_for_subscription(
    db: AsyncSession,
    subscription_id: int | None,
    mode: str,
) -> tuple[int, int | None]:
    if not subscription_id:
        return 5, None
    sub = await db.get(Subscription, subscription_id)
    if not sub:
        return 5, None
    if mode in ("weekly", "trends"):
        fetch_limit = clamp_tracking_limit(sub.weekly_fetch_limit)
        return fetch_limit, min(clamp_tracking_limit(sub.weekly_brief_limit), fetch_limit)
    fetch_limit = clamp_tracking_limit(sub.daily_fetch_limit)
    return fetch_limit, min(clamp_tracking_limit(sub.daily_brief_limit), fetch_limit)


async def _latest_digest(db: AsyncSession, digest_type: str, subscription_id: int | None) -> Digest | None:
    q = select(Digest).where(Digest.digest_type == digest_type).order_by(Digest.created_at.desc()).limit(1)
    if subscription_id is not None:
        q = q.where(Digest.subscription_id == subscription_id)
    r = await db.execute(q)
    return r.scalar_one_or_none()


async def _run_tracker(
    db: AsyncSession,
    message: str,
    mode: str,
) -> tuple[str, dict]:
    mode = normalize_tracker_mode(mode)
    sub_id, keywords, arxiv_cat, sub_name = await _pick_subscription(db, message)
    digest_type = {"daily": "daily", "weekly": "weekly", "trends": "trends", "fetch_only": "daily"}.get(mode, "daily")
    _, period_key = current_tracker_period(mode)
    max_results, brief_limit = await _tracker_limits_for_subscription(db, sub_id, mode)

    tracker_run, task, reused = await get_or_create_tracker_run(
        db,
        mode=mode,
        subscription_id=sub_id,
        keywords=keywords,
        arxiv_category=arxiv_cat,
        max_results=max_results,
        brief_limit=brief_limit,
        generate_briefs=mode != "fetch_only",
        force_refresh=wants_fresh_run(message),
    )

    if mode != "fetch_only" and not wants_fresh_run(message):
        cached = await _current_period_digest(
            db,
            digest_type if mode != "recommend" else "daily",
            sub_id,
            tracker_run.period_key or period_key,
        )
        if cached and cached.content_markdown:
            if not tracker_run.digest_id:
                tracker_run.digest_id = cached.id
                tracker_run.status = TaskStatus.completed
                task.status = TaskStatus.completed
                if not task.result:
                    task.result = {
                        "mode": mode,
                        "digest": cached.content_markdown,
                        "digest_id": cached.id,
                        "tracker_run_id": tracker_run.id,
                        "topic_key": tracker_run.topic_key,
                        "run_date": tracker_run.run_date.isoformat(),
                        "period_key": tracker_run.period_key,
                        "source": "period_cache",
                    }
                await db.commit()
            header = f"📰 **{cached.title}**（{tracker_run.period_key} 缓存结果）\n\n"
            body = header + cached.content_markdown
            return body, {
                "intent": ("tracker", mode),
                "digest_id": cached.id,
                "task_id": task.id,
                "tracker_run_id": tracker_run.id,
                "period_key": tracker_run.period_key,
                "run_date": tracker_run.run_date.isoformat(),
                "source": "period_cache",
                "subscription_id": sub_id,
                "subscription_name": sub_name,
            }

    payload = {
        **(task.input_payload or {}),
        "tracker_run_id": tracker_run.id,
        "topic_key": tracker_run.topic_key,
        "run_date": tracker_run.run_date,
        "period_key": tracker_run.period_key,
        "force_refresh": wants_fresh_run(message),
    }

    if reused and task.status == TaskStatus.completed and isinstance(task.result, dict):
        digest_md = task.result.get("digest") or ""
        if digest_md and not wants_fresh_run(message):
            header = f"📰 **TrackerAgent · {mode}**（订阅：{sub_name}，周期：{tracker_run.period_key}，已复用任务）\n\n"
            return header + digest_md, {
                "intent": ("tracker", mode),
                "digest_id": tracker_run.digest_id,
                "task_id": task.id,
                "tracker_run_id": tracker_run.id,
                "period_key": tracker_run.period_key,
                "run_date": tracker_run.run_date.isoformat(),
                "source": "reused_task",
                "subscription_id": sub_id,
                "subscription_name": sub_name,
            }

    try:
        result = await run_tracker_workflow(db, task, **payload)
    except Exception as e:
        return (
            f"⚠️ TrackerAgent 执行失败：{e}\n\n请检查 LLM API 与 arXiv 网络，或稍后在「前沿跟踪」重试。",
            {"intent": ("tracker", mode), "error": str(e)},
        )

    if mode == "fetch_only":
        summary = (result or {}).get("summary") or {}
        msg = summary.get("message") or f"采集完成，新增 {result.get('tracked_count', 0)} 篇。"
        return f"📥 **TrackerAgent · 仅采集**\n\n{msg}", {
            "intent": ("tracker", mode),
            "task_id": task.id,
            "source": "tracker_workflow",
        }

    digest_md = (result or {}).get("digest") or ""
    if digest_md:
        header = f"📰 **TrackerAgent · {'日报' if mode == 'daily' else '周报' if mode == 'weekly' else '热点'}**（订阅：{sub_name}，周期：{result.get('period_key') or tracker_run.period_key}）\n\n"
        return header + digest_md, {
            "intent": ("tracker", mode),
            "digest_id": result.get("digest_id"),
            "task_id": task.id,
            "tracker_run_id": tracker_run.id,
            "period_key": result.get("period_key") or tracker_run.period_key,
            "run_date": result.get("run_date") or tracker_run.run_date.isoformat(),
            "source": "tracker_workflow",
            "subscription_id": sub_id,
            "subscription_name": sub_name,
        }

    return (
        f"TrackerAgent 已完成（`{mode}`），跟踪 {result.get('tracked_count', 0)} 篇，但未生成日报正文。",
        {"intent": ("tracker", mode), "task_id": task.id},
    )


async def _tracker_feed(db: AsyncSession, message: str) -> tuple[str, dict]:
    sub_id, _, _, sub_name = await _pick_subscription(db, message)
    papers = await list_tracked_feed(db, sub_id, limit=8)
    if not papers:
        return (
            "暂无前沿跟踪记录。可以说「生成今日日报」或前往「前沿跟踪」运行。",
            {"intent": ("tracker", "feed")},
        )
    lines = [f"📋 **TrackerAgent · 前沿精选**（{sub_name}）\n"]
    for i, p in enumerate(papers, 1):
        brief = (p.brief_markdown or p.abstract or "")[:200].replace("\n", " ")
        lines.append(f"{i}. **{p.title}**  \n   {p.authors or ''} · `{p.arxiv_id}`  \n   {brief}…\n")
    return "\n".join(lines), {"intent": ("tracker", "feed"), "count": len(papers)}


async def execute_specialist(
    db: AsyncSession,
    intent: tuple[str, str],
    user_message: str,
    *,
    conv: Conversation,
    paper_text: str | None = None,
    paper_title: str | None = None,
) -> tuple[str, str, dict]:
    """执行专家任务，返回 (reply, agent_display_name, meta)。"""
    agent, action = intent
    has_inline_paper = bool(paper_text and paper_text.strip())

    if agent == "tracker":
        if action == "feed":
            reply, meta = await _tracker_feed(db, user_message)
            return reply, display_name(intent), meta
        if action in ("daily", "weekly", "trends", "fetch_only", "recommend"):
            reply, meta = await _run_tracker(db, user_message, action if action != "recommend" else "daily")
            return reply, display_name(intent), meta

    if agent == "librarian" and action == "download":
        arxiv_id = extract_arxiv_id(user_message)
        if not arxiv_id:
            return (
                "请提供 arXiv ID，例如：`2401.12345`",
                "LibrarianAgent",
                {"intent": intent, "error": "missing_arxiv_id"},
            )
        result = await librarian_agent.download_paper(arxiv_id)
        if result.get("success"):
            reply = f"✅ **LibrarianAgent**：{result['message']}\n\n- arXiv: `{result['arxiv_id']}`"
        else:
            reply = f"❌ 下载失败：{result.get('message', '未知错误')}"
        return reply, "LibrarianAgent", {"intent": intent, **result}

    if has_inline_paper:
        paper = None
        resolve_err = None
        body = paper_text.strip()
        title = paper_title or "临时论文"
    else:
        paper, resolve_err = await _resolve_paper(db, conv, user_message)
        body = await _paper_body(paper, None)
        title = paper.title if paper else (paper_title or "")

    if resolve_err:
        return resolve_err, "MainAgent", {"intent": intent, "error": "paper_resolve_failed"}

    if agent in ("reader", "builder") and not body.strip():
        if paper:
            return (
                f"已匹配文献库论文 **{paper.title}**，但尚无可用正文（请等待 PDF 解析完成，或确认已上传摘要）。",
                "MainAgent",
                {"intent": intent, "error": "no_paper_content", "paper_id": paper.id},
            )
        return (
            "需要论文内容才能执行该任务。请在消息中写明文献库中的论文名称（如「为 FacNet 生成 PPT」），"
            "或先在文献库打开该论文后再对话。",
            "MainAgent",
            {"intent": intent, "error": "no_paper_context"},
        )

    if agent == "reader":
        if action == "understand":
            text = await reader_agent.understand(body, user_message)
            return f"📖 **ReaderAgent · 全文理解**（{title}）\n\n{text}", "ReaderAgent", {"intent": intent, "paper_id": paper.id if paper else None}
        if action == "extract":
            understanding = await _latest_artifact(db, paper.id, "understanding") if paper else ""
            text = await reader_agent.extract_implementation(body, understanding)
            return f"🔧 **ReaderAgent · 实现提取**（{title}）\n\n{text}", "ReaderAgent", {"intent": intent, "paper_id": paper.id if paper else None}
        if action == "rag":
            if not paper:
                return "RAG 需要绑定论文，请从文献库进入后再提问。", "MainAgent", {"intent": intent, "error": "paper_id_required"}
            if paper.parse_status != "completed" and not paper.parsed_markdown:
                return "论文尚未解析完成，请稍后再试。", "MainAgent", {"intent": intent, "error": "parse_pending"}
            task = AgentTask(task_type="paper_qa", status=TaskStatus.pending, paper_id=paper.id, input_payload={"question": user_message})
            db.add(task)
            await db.flush()
            result = await run_qa_task(db, task, paper, user_message)
            answer = (result or {}).get("answer", "未能生成回答。")
            return f"💬 **ReaderAgent · RAG**（{title}）\n\n{answer}", "ReaderAgent", {
                "intent": intent,
                "task_id": task.id,
                "sources": (result or {}).get("sources"),
            }

    if agent == "builder":
        understanding = await _latest_artifact(db, paper.id, "understanding") if paper else ""
        impl_notes = await _latest_artifact(db, paper.id, "implementation") if paper else ""
        if action == "code":
            if not impl_notes:
                impl_notes = await reader_agent.extract_implementation(
                    body, understanding or await reader_agent.understand(body, "简要理解")
                )
            text = await builder_agent.generate_code(impl_notes)
            return f"💻 **BuilderAgent · 代码骨架**（{title}）\n\n{text}", "BuilderAgent", {"intent": intent}
        if action == "slides":
            if not understanding:
                understanding = await reader_agent.understand(body, "生成汇报摘要")
            slides = await builder_agent.generate_slides(understanding, impl_notes)
            outline = slides.get("outline") or slides.get("speech_script") or str(slides)
            bound = f"（已匹配文献库：{title}）" if paper else ""
            pptx_path = None
            download_url = None
            if paper:
                try:
                    pptx_path = export_pptx(paper.id, title or paper.title, slides)
                    if pptx_path:
                        download_url = f"/api/artifacts/download/pptx/{paper.id}"
                except Exception:
                    pptx_path = None
                    download_url = None
            if download_url:
                outline += f"\n\n✅ 已导出 PPTX，可下载：`{download_url}`"
            return (
                f"📊 **BuilderAgent · 汇报材料**{bound}\n\n{outline}",
                "BuilderAgent",
                {
                    "intent": intent,
                    "paper_id": paper.id if paper else None,
                    "slides_meta": slides,
                    "pptx_path": pptx_path,
                    "download_url": download_url,
                },
            )

    raise ValueError(f"未支持的专家任务: {agent}/{action}")
