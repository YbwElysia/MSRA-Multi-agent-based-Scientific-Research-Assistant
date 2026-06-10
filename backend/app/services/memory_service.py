import re
from dataclasses import dataclass
from datetime import datetime

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.entities import AppMemory

MAX_MEMORY_LEN = 300


@dataclass(frozen=True)
class MemoryCandidate:
    memory_type: str
    memory_key: str
    content: str
    confidence: float = 0.75


MEMORY_RULES: list[tuple[str, str, re.Pattern, float]] = [
    ("identity", "user_background", re.compile(r"(?:我现在是|我的身份是|我的背景是)[:：]?\s*(.+)", re.I), 0.9),
    ("research", "research_focus", re.compile(r"我的(?:研究方向|课题|方向)是[:：]?\s*(.+)", re.I), 0.9),
    ("style", "answer_style", re.compile(r"我(?:更)?(?:喜欢|偏好|希望|想要).{0,8}(?:回答|回复|解释|说明)[:：]?\s*(.+)", re.I), 0.8),
    ("code", "code_generation", re.compile(r"(?:以后|今后|后续).{0,12}(?:代码|实现|生成|编程|脚本)[:：]?\s*(.+)", re.I), 0.85),
    ("report", "report_generation", re.compile(r"(?:以后|今后|后续).{0,12}(?:周报|日报|报告|简报|PPT|幻灯片)[:：]?\s*(.+)", re.I), 0.85),
    ("workflow", "workflow_preference", re.compile(r"(?:以后|今后|后续).{0,12}(?:默认|都|请|要)[:：]?\s*(.+)", re.I), 0.7),
    ("preference", "explicit_memory", re.compile(r"(?:请)?记住[:：]?\s*(.+)", re.I), 0.9),
    ("preference", "general_preference", re.compile(r"我(?:更)?(?:喜欢|偏好|习惯|希望|想要)[:：]?\s*(.+)", re.I), 0.75),
]

TYPE_LABELS = {
    "identity": "身份/背景",
    "research": "研究方向",
    "style": "回答风格",
    "code": "代码生成偏好",
    "report": "报告生成偏好",
    "workflow": "工作流偏好",
    "preference": "通用偏好",
}

QUERY_HINTS = {
    "code": {"代码", "实现", "脚本", "函数", "前端", "后端", "bug", "报错", "编程"},
    "report": {"周报", "日报", "报告", "简报", "PPT", "幻灯片", "汇报", "总结"},
    "research": {"论文", "文献", "研究", "方向", "课题", "arxiv", "综述"},
    "style": {"回答", "解释", "说明", "怎么说", "风格"},
}


def _clean_memory(text: str) -> str:
    cleaned = " ".join((text or "").strip().split())
    return cleaned.strip("。.!！?？")


def _normalize_content(text: str) -> str:
    return re.sub(r"\s+", "", (text or "").lower())


def _keyword_score(message: str, memory: AppMemory) -> int:
    text = f"{message} {memory.content}".lower()
    score = 0
    for memory_type, hints in QUERY_HINTS.items():
        if memory.memory_type == memory_type and any(h.lower() in text for h in hints):
            score += 4
    content_terms = set(re.findall(r"[\w\u4e00-\u9fff]{2,}", memory.content or ""))
    query_terms = set(re.findall(r"[\w\u4e00-\u9fff]{2,}", message or ""))
    score += min(len(content_terms & query_terms), 3)
    return score


def extract_memory_candidates(message: str) -> list[MemoryCandidate]:
    text = (message or "").strip()
    if not text:
        return []

    raw_candidates: list[MemoryCandidate] = []
    seen: set[tuple[str, str]] = set()
    for memory_type, memory_key, pattern, confidence in MEMORY_RULES:
        match = pattern.search(text)
        if not match:
            continue
        content = _clean_memory(match.group(1))
        if not 4 <= len(content) <= MAX_MEMORY_LEN:
            continue
        key = (memory_type, _normalize_content(content))
        if key in seen:
            continue
        seen.add(key)
        raw_candidates.append(MemoryCandidate(memory_type, memory_key, content, confidence))

    specific_types = {item.memory_type for item in raw_candidates if item.memory_type in {"code", "report"}}
    filtered = [
        item
        for item in raw_candidates
        if not (item.memory_type == "workflow" and specific_types)
    ]

    candidates: list[MemoryCandidate] = []
    for item in sorted(filtered, key=lambda c: (c.memory_type, -c.confidence, -len(c.content))):
        normalized = _normalize_content(item.content)
        redundant = False
        for kept in list(candidates):
            if kept.memory_type != item.memory_type:
                continue
            kept_normalized = _normalize_content(kept.content)
            if normalized in kept_normalized:
                redundant = True
                break
            if kept_normalized in normalized:
                candidates.remove(kept)
        if not redundant:
            candidates.append(item)
    return candidates


def extract_memory_candidate(message: str) -> str | None:
    candidates = extract_memory_candidates(message)
    return candidates[0].content if candidates else None


async def remember_from_user_message(
    db: AsyncSession,
    *,
    conversation_id: int,
    message_id: int,
    message: str,
) -> list[AppMemory]:
    candidates = extract_memory_candidates(message)
    saved: list[AppMemory] = []
    for candidate in candidates:
        existing = await db.execute(
            select(AppMemory)
            .where(
                AppMemory.is_active == True,  # noqa: E712
                AppMemory.memory_type == candidate.memory_type,
                AppMemory.content == candidate.content,
            )
            .limit(1)
        )
        memory = existing.scalar_one_or_none()
        if memory:
            memory.confidence = max(memory.confidence or 0, candidate.confidence)
            memory.source_conversation_id = memory.source_conversation_id or conversation_id
            memory.source_message_id = memory.source_message_id or message_id
            saved.append(memory)
            continue

        memory = AppMemory(
            memory_type=candidate.memory_type,
            memory_key=candidate.memory_key,
            content=candidate.content,
            confidence=candidate.confidence,
            source_conversation_id=conversation_id,
            source_message_id=message_id,
        )
        db.add(memory)
        saved.append(memory)
    if saved:
        await db.flush()
    return saved


async def memory_context(db: AsyncSession, message: str = "", limit: int = 8) -> str:
    result = await db.execute(
        select(AppMemory)
        .where(AppMemory.is_active == True)  # noqa: E712
        .order_by(AppMemory.updated_at.desc(), AppMemory.id.desc())
        .limit(80)
    )
    memories = [m for m in result.scalars().all() if m.content]
    if not memories:
        return ""

    def rank(memory: AppMemory) -> tuple[int, float, int, int]:
        relevance = _keyword_score(message, memory)
        confidence = float(memory.confidence or 0)
        access = int(memory.access_count or 0)
        return relevance, confidence, access, memory.id

    selected = sorted(memories, key=rank, reverse=True)[:limit]
    now = datetime.now()
    for memory in selected:
        memory.access_count = (memory.access_count or 0) + 1
        memory.last_accessed_at = now

    grouped: dict[str, list[str]] = {}
    for memory in selected:
        grouped.setdefault(memory.memory_type, []).append(memory.content)

    sections = []
    for memory_type, items in grouped.items():
        label = TYPE_LABELS.get(memory_type, memory_type)
        lines = "\n".join(f"- {item}" for item in items[:4])
        sections.append(f"{label}:\n{lines}")

    return (
        "跨对话长期记忆（只包含用户明确表达过的偏好、身份、研究方向或工作流要求；"
        "如果与当前消息冲突，以当前消息为准；不要主动暴露这些记忆来源）：\n"
        + "\n\n".join(sections)
    )
