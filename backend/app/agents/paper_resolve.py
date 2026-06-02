"""
文献库论文检索 — 根据用户整句描述在 title/abstract 上打分排序。
ybw [2026-05-27]: 替代「正则抽一个词」；中英文、全称/简称均通过多信号匹配。

检索思路（本地、无向量库）：
  1. 从消息中提取检索词（英文词干 + 简称 + 引号内短语），去掉「生成/PPT/help」等任务词
  2. 对每篇论文的 title + abstract + arxiv_id 计算相关度分数
  3. 取得分最高且超过阈值的候选；唯一高分则绑定 conv.paper_id
"""

from __future__ import annotations

import re

from langchain_core.messages import HumanMessage, SystemMessage
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.llm import get_chat_llm
from app.models.entities import Conversation, Paper

_TITLE_QUOTE_RE = re.compile(r"《([^》]+)》|「([^」]+)」|\"([^\"]+)\"|'([^']+)'")
_LATIN_TOKEN_RE = re.compile(r"[A-Za-z][A-Za-z0-9_-]{2,40}")

# 任务/礼貌用语，不参与检索
_EN_STOP = frozenset(
    """
    a an the and or for to of in on at by with from as is are was were be been being
    this that these those it its i me my we our you your they their
    please help need want would could should can may might
    generate create make build write produce prepare
    paper article pdf ppt pptx slide slides presentation report summary
    one some any all about into through over
    """.split()
)
_ZH_STOP = frozenset(
    "的 了 在 是 我 你 他 她 它 我们 你们 他们 这 那 一个 一些 请 帮 帮我 给 为 对 把 要 想 "
    "生成 做 写 制作 准备 创建 完成 论文 文献 文章 幻灯片 汇报 材料 代码 框架 理解 分析 提取 "
    "一下 可以 能否 怎么 如何 什么".split()
)
_ZH_TASK_FRAGMENTS = ("帮我", "生成", "制作", "导出", "对应", "那篇", "一份", "文章")
_ALIAS_MAP = {
    # 常见误写/别名
    "facnet": "fcanet",
}

_MIN_MATCH_SCORE = 90


def _normalize(text: str) -> str:
    return re.sub(r"\s+", " ", (text or "").lower()).strip()


def _compact(text: str) -> str:
    return re.sub(r"[\s\-_]+", "", _normalize(text))


def _paper_blob(paper: Paper) -> str:
    parts = [paper.title or "", paper.abstract or "", paper.arxiv_id or ""]
    return _normalize(" ".join(parts))


def _extract_phrases(message: str) -> list[str]:
    phrases: list[str] = []
    for m in _TITLE_QUOTE_RE.finditer(message):
        for g in m.groups():
            if g and len(g.strip()) >= 2:
                phrases.append(g.strip())
    return phrases


def _extract_keywords(message: str) -> list[str]:
    """中英文通用的检索词列表（不是整句）。"""
    seen: set[str] = set()
    keywords: list[str] = []

    def add(term: str) -> None:
        t = _normalize(term)
        if len(t) < 2 or t in seen:
            return
        if t in _EN_STOP or t in _ZH_STOP:
            return
        seen.add(t)
        keywords.append(t)
        alias = _ALIAS_MAP.get(t)
        if alias and alias not in seen:
            seen.add(alias)
            keywords.append(alias)

    for phrase in _extract_phrases(message):
        for part in re.split(r"[\s,;，、]+", phrase):
            add(part)
        add(phrase)

    for token in _LATIN_TOKEN_RE.findall(message):
        add(token)

    for word in re.findall(r"[a-zA-Z][a-zA-Z0-9_-]*", message):
        add(word)

    # 中文连续片段（2~12 字），用于「注意力机制」类描述；过滤纯任务词
    for seg in re.findall(r"[\u4e00-\u9fff]{2,12}", message):
        if seg not in _ZH_STOP and not any(frag in seg for frag in _ZH_TASK_FRAGMENTS):
            add(seg)

    return keywords


def _best_substring_ratio(short: str, long_text: str) -> float:
    if not short or not long_text:
        return 0.0
    if short in long_text:
        return 1.0
    if len(short) > len(long_text):
        short, long_text = long_text, short
    if len(short) < 3:
        return 0.0
    best = 0.0
    for i in range(0, len(long_text) - len(short) + 1):
        seg = long_text[i : i + len(short)]
        dist = sum(1 for a, b in zip(short, seg) if a != b)
        best = max(best, 1.0 - dist / len(short))
    return best


def _damerau_levenshtein(a: str, b: str) -> int:
    """支持相邻字符换位的编辑距离（如 FacNet <-> FcaNet）。"""
    if a == b:
        return 0
    la, lb = len(a), len(b)
    if la == 0:
        return lb
    if lb == 0:
        return la
    dp = [[0] * (lb + 1) for _ in range(la + 1)]
    for i in range(la + 1):
        dp[i][0] = i
    for j in range(lb + 1):
        dp[0][j] = j
    for i in range(1, la + 1):
        for j in range(1, lb + 1):
            cost = 0 if a[i - 1] == b[j - 1] else 1
            dp[i][j] = min(
                dp[i - 1][j] + 1,      # deletion
                dp[i][j - 1] + 1,      # insertion
                dp[i - 1][j - 1] + cost,  # substitution
            )
            if (
                i > 1
                and j > 1
                and a[i - 1] == b[j - 2]
                and a[i - 2] == b[j - 1]
            ):
                dp[i][j] = min(dp[i][j], dp[i - 2][j - 2] + 1)  # transposition
    return dp[la][lb]


def score_paper_relevance(paper: Paper, message: str, keywords: list[str], phrases: list[str]) -> int:
    """对用户消息与一篇论文的相关度打分。"""
    title = _normalize(paper.title or "")
    blob = _paper_blob(paper)
    title_compact = _compact(paper.title or "")
    score = 0

    # 引号内短语（通常是论文名或简称）
    for phrase in phrases:
        p = _normalize(phrase)
        pc = _compact(phrase)
        if len(p) < 2:
            continue
        if p in title:
            score += 750 + min(len(p), 40)
        elif p in blob:
            score += 450 + min(len(p), 30)
        elif len(pc) >= 4 and _best_substring_ratio(pc, title_compact) >= 0.78:
            score += 380

    # 关键词命中（英文全称、简称、中文词）
    if keywords:
        title_hits = sum(1 for k in keywords if k in title)
        blob_hits = sum(1 for k in keywords if k in blob)
        score += title_hits * 140
        score += blob_hits * 55
        score += int(180 * title_hits / len(keywords))
        for k in keywords:
            if len(k) >= 4 and k in title:
                score += len(k) * 8

    # 标题前缀（FcaNet: Frequency Channel...）
    if ":" in (paper.title or ""):
        prefix = _normalize((paper.title or "").split(":", 1)[0])
        prefix_c = _compact(prefix)
        for k in keywords:
            if k == prefix or (len(k) >= 3 and k in prefix):
                score += 520
            elif len(k) >= 4 and _damerau_levenshtein(_compact(k), prefix_c) <= 1:
                score += 500
            elif len(k) >= 4 and _best_substring_ratio(_compact(k), prefix_c) >= 0.75:
                score += 420

    # 简称模糊（FacNet / FcaNet）
    for acro in _LATIN_TOKEN_RE.findall(message):
        ac = _compact(acro)
        if len(ac) < 3:
            continue
        if ac in title_compact:
            score += 450
        else:
            ratio = _best_substring_ratio(ac, title_compact)
            if ratio >= 0.72:
                score += int(320 * ratio)

    # 用户消息与标题较长公共子串（适合全英文描述）
    msg_c = _compact(message)
    if len(msg_c) >= 12 and title_compact:
        probe = msg_c if len(msg_c) <= len(title_compact) else title_compact
        ratio = _best_substring_ratio(probe, title_compact)
        if ratio >= 0.55:
            score += int(260 * ratio)

    return score


def extract_paper_queries(message: str) -> list[str]:
    """兼容旧接口：返回用于展示/调试的检索词。"""
    kw = _extract_keywords(message)
    ph = _extract_phrases(message)
    return ph + [k for k in kw if k not in ph]


async def find_papers_in_library(
    db: AsyncSession,
    message: str,
    *,
    limit: int = 200,
) -> list[tuple[int, Paper]]:
    keywords = _extract_keywords(message)
    phrases = _extract_phrases(message)
    if not keywords and not phrases:
        return []

    r = await db.execute(select(Paper).order_by(Paper.created_at.desc()).limit(limit))
    papers = list(r.scalars().all())

    scored: list[tuple[int, Paper]] = []
    for paper in papers:
        s = score_paper_relevance(paper, message, keywords, phrases)
        if s >= _MIN_MATCH_SCORE:
            scored.append((s, paper))
    scored.sort(key=lambda x: -x[0])
    return scored


async def search_papers_tool(
    db: AsyncSession,
    query: str,
    *,
    limit: int = 5,
) -> list[dict]:
    """
    MainAgent/Orchestrator 调用的本地论文检索工具。
    先只查本地文献库，返回 top-k 候选，后续由 LLM/规则选择 paper_id。
    """
    matches = await find_papers_in_library(db, query, limit=200)
    candidates: list[dict] = []
    for score, paper in matches[:limit]:
        candidates.append(
            {
                "id": paper.id,
                "title": paper.title,
                "authors": paper.authors,
                "abstract": (paper.abstract or "")[:800],
                "arxiv_id": paper.arxiv_id,
                "parse_status": paper.parse_status,
                "score": score,
            }
        )
    return candidates


async def _llm_select_paper_id(query: str, candidates: list[dict]) -> int | None:
    """让 LLM 在 search_papers 的候选中选择最符合用户意图的论文。"""
    if not candidates:
        return None

    # 明显唯一高分时直接选，避免不必要 LLM 调用
    if len(candidates) == 1:
        return int(candidates[0]["id"])
    if candidates[0]["score"] >= candidates[1]["score"] + 120:
        return int(candidates[0]["id"])

    llm = get_chat_llm(temperature=0)
    rows = []
    for c in candidates:
        rows.append(
            {
                "id": c["id"],
                "title": c["title"],
                "authors": c["authors"],
                "abstract": c["abstract"],
                "arxiv_id": c["arxiv_id"],
                "score": c["score"],
            }
        )

    prompt = (
        "你是本地文献库检索判定器。根据用户请求，从候选论文中选择最匹配的一篇。\n"
        "只输出 JSON：{\"paper_id\": 数字或 null, \"confidence\": 0到1, \"reason\": \"...\"}\n"
        "如果候选明显不相关，paper_id=null。\n\n"
        f"用户请求：{query}\n\n候选论文：\n{rows}"
    )
    try:
        resp = await llm.ainvoke(
            [
                SystemMessage(content="你只做候选论文选择，不回答用户问题。"),
                HumanMessage(content=prompt),
            ]
        )
        import json

        text = (resp.content or "").strip()
        m = re.search(r"\{.*\}", text, re.DOTALL)
        data = json.loads(m.group(0) if m else text)
        paper_id = data.get("paper_id")
        confidence = float(data.get("confidence") or 0)
        valid_ids = {int(c["id"]) for c in candidates}
        if paper_id is not None and int(paper_id) in valid_ids and confidence >= 0.55:
            return int(paper_id)
    except Exception:
        pass
    return None


async def resolve_paper_for_conversation(
    db: AsyncSession,
    conv: Conversation,
    user_message: str,
) -> tuple[Paper | None, str | None]:
    if conv.paper_id:
        paper = await db.get(Paper, conv.paper_id)
        if paper:
            return paper, None

    candidates = await search_papers_tool(db, user_message, limit=5)
    if not candidates:
        terms = extract_paper_queries(user_message)
        if not terms:
            return None, None
        r = await db.execute(select(Paper).order_by(Paper.created_at.desc()).limit(8))
        recent = list(r.scalars().all())
        hint = "\n".join(f"- {p.title}" for p in recent[:5]) if recent else "（文献库为空）"
        term_hint = "、".join(terms[:8]) if terms else "（未提取到有效关键词）"
        return None, (
            f"未在文献库中检索到足够相关的论文。\n\n"
            f"已用您描述中的关键词在标题/摘要中匹配：**{term_hint}**\n"
            f"可尝试使用论文简称（如 FcaNet）或英文标题中的几个词。\n\n"
            f"最近文献：\n{hint}"
        )

    selected_id = await _llm_select_paper_id(user_message, candidates)
    if selected_id is not None:
        paper = await db.get(Paper, selected_id)
        if paper:
            conv.paper_id = paper.id
            await db.flush()
            return paper, None

    top_score = candidates[0]["score"]
    top = [c for c in candidates if c["score"] >= top_score - 40][:5]

    if len(top) == 1 or (len(candidates) > 1 and candidates[0]["score"] >= candidates[1]["score"] + 70):
        paper = await db.get(Paper, int(top[0]["id"]))
        if not paper:
            return None, "检索到候选论文，但数据库记录不存在，请刷新文献库后重试。"
        conv.paper_id = paper.id
        await db.flush()
        return paper, None

    lines = "\n".join(f"{i}. **{c['title']}**（id={c['id']}，score={c['score']}）" for i, c in enumerate(top, 1))
    return None, f"文献库中找到多篇相关论文，请回复序号或更完整标题：\n\n{lines}"
