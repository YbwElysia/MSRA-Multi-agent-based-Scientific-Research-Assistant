"""
TrackerAgent 工具集 — 对应 DailyArXiv / arXivDigest 等「采集 + LLM 整理」思路。

工具名称与职责：
- arxiv_daily_fetch: 按关键词/分类拉取最新 arXiv（等同 Daily Papers 数据源）
- papers_dedupe: 与订阅历史、文献库去重
- papers_rank_cluster: 相关性排序与主题归类（LLM）
- paper_brief_generate: 单篇「题目+核心问题+方法+贡献」简报（LLM）
- library_recommend: 基于用户文献库的个性化推荐（LLM + 规则）
- digest_compose: 合成日报/周报/热点趋势（LLM）
"""

from __future__ import annotations

import json
import re
from typing import Any

from langchain_core.messages import HumanMessage, SystemMessage

from app.core.llm import get_chat_llm
from app.services.arxiv_service import fetch_arxiv_papers_with_meta


POLITE_PREFIX_RE = re.compile(
    r"^\s*(好的[，,。\s]*)?"
    r"(这是|以下是|下面是|根据您提供的(?:\d+篇)?论文(?:信息)?[，,。\s]*(?:生成的)?|我为您生成的)"
    r".*?(?=\n#|\n##|#|##)",
    re.DOTALL,
)


def tool_arxiv_daily_fetch(
    keywords: str,
    arxiv_category: str | None = None,
    max_results: int = 20,
    mode: str = "daily",
) -> tuple[list[dict], dict]:
    """工具：arxiv_daily_fetch — 从 arXiv 获取最新论文（类似 Daily Papers 数据源）。"""
    query = keywords.strip() or "all"
    papers, fetch_meta = fetch_arxiv_papers_with_meta(query, max_results=max_results, category=arxiv_category)
    meta = {
        "tool": "arxiv_daily_fetch",
        "query": query,
        "category": arxiv_category,
        "count": len(papers),
        "mode": mode,
        **fetch_meta,
        "source": "arxiv API (papers sorted by submission date)",
    }
    return papers, meta


def tool_papers_dedupe(
    papers: list[dict],
    seen_arxiv_ids: set[str],
    library_arxiv_ids: set[str],
) -> tuple[list[dict], dict]:
    """工具：papers_dedupe — 去除已跟踪与已在文献库中的论文。"""
    new_papers = []
    skipped = []
    for p in papers:
        aid = p.get("arxiv_id", "")
        if aid in seen_arxiv_ids:
            skipped.append({"arxiv_id": aid, "reason": "subscription_seen"})
        elif aid in library_arxiv_ids:
            skipped.append({"arxiv_id": aid, "reason": "in_library"})
        else:
            new_papers.append(p)
    meta = {
        "tool": "papers_dedupe",
        "input": len(papers),
        "new": len(new_papers),
        "skipped": len(skipped),
        "skipped_detail": skipped[:10],
    }
    return new_papers, meta


async def tool_papers_rank_cluster(
    papers: list[dict],
    interest_keywords: str,
) -> tuple[list[dict], dict]:
    """工具：papers_rank_cluster — LLM 主题归类与相关性打分排序。"""
    if not papers:
        return [], {"tool": "papers_rank_cluster", "count": 0}

    llm = get_chat_llm()
    compact = [
        {
            "arxiv_id": p["arxiv_id"],
            "title": p["title"][:200],
            "abstract": (p.get("abstract") or "")[:400],
            "categories": p.get("categories", []),
        }
        for p in papers
    ]
    resp = await llm.ainvoke(
        [
            SystemMessage(
                content=(
                    "你是 TrackerAgent 的排序工具。根据用户研究方向，为每篇论文输出："
                    "relevance_score(0-1)、topic_tags(列表)、rank(整数，1最相关)、"
                    "reading_tags(从 值得精读/快速浏览/适合复现/适合综述引用/方法参考/弱相关 中选1-3个)、"
                    "reading_reason(一句话说明应该怎么读)。"
                    "返回 JSON 数组，与输入论文 arxiv_id 一一对应。"
                )
            ),
            HumanMessage(
                content=f"研究方向关键词: {interest_keywords}\n\n论文:\n{json.dumps(compact, ensure_ascii=False)}"
            ),
        ]
    )
    text = resp.content or "[]"
    if "```" in text:
        text = text.split("```")[1].replace("json", "").strip()
    try:
        scores = json.loads(text)
        if isinstance(scores, dict):
            scores = scores.get("papers", [])
    except json.JSONDecodeError:
        scores = []

    score_map = {s.get("arxiv_id"): s for s in scores if isinstance(s, dict)}
    enriched = []
    for p in papers:
        s = score_map.get(p["arxiv_id"], {})
        enriched.append(
            {
                **p,
                "relevance_score": float(s.get("relevance_score", 0.5)),
                "topic_tags": s.get("topic_tags", []),
                "reading_tags": s.get("reading_tags", []),
                "reading_reason": s.get("reading_reason"),
                "rank": int(s.get("rank", 999)),
            }
        )
    enriched.sort(key=lambda x: (x.get("rank", 999), -x.get("relevance_score", 0)))

    topics: dict[str, int] = {}
    for p in enriched:
        for t in p.get("topic_tags") or []:
            topics[t] = topics.get(t, 0) + 1

    meta = {
        "tool": "papers_rank_cluster",
        "count": len(enriched),
        "topic_distribution": topics,
    }
    return enriched, meta


async def tool_paper_brief_generate(paper: dict) -> tuple[str, dict]:
    """工具：paper_brief_generate — 生成结构化单篇简报。"""
    llm = get_chat_llm(temperature=0.2)
    resp = await llm.ainvoke(
        [
            SystemMessage(
                content=(
                    "你是 TrackerAgent 简报工具。为论文生成 Markdown 简报，必须包含四段：\n"
                    "## 题目\n## 核心问题\n## 方法\n## 贡献\n"
                    "每段 2-4 句，中文，客观准确。"
                )
            ),
            HumanMessage(
                content=(
                    f"标题: {paper.get('title')}\n"
                    f"作者: {paper.get('authors')}\n"
                    f"摘要: {paper.get('abstract')}"
                )
            ),
        ]
    )
    brief = resp.content or ""
    meta = {"tool": "paper_brief_generate", "arxiv_id": paper.get("arxiv_id"), "chars": len(brief)}
    return brief, meta


async def tool_library_recommend(
    candidate_papers: list[dict],
    library_papers: list[dict],
    top_k: int = 10,
) -> tuple[list[dict], dict]:
    """工具：library_recommend — 根据文献库兴趣推荐 arXiv 新论文。"""
    if not candidate_papers:
        return [], {"tool": "library_recommend", "count": 0}
    if not library_papers:
        return candidate_papers[:top_k], {
            "tool": "library_recommend",
            "note": "文献库为空，返回按时间排序的候选",
            "count": min(top_k, len(candidate_papers)),
        }

    llm = get_chat_llm()
    lib_compact = [
        {"title": p.get("title", "")[:120], "abstract": (p.get("abstract") or "")[:300]}
        for p in library_papers[:15]
    ]
    cand_compact = [
        {"arxiv_id": p["arxiv_id"], "title": p["title"][:120], "abstract": (p.get("abstract") or "")[:300]}
        for p in candidate_papers[:25]
    ]
    resp = await llm.ainvoke(
        [
            SystemMessage(
                content=(
                    "你是个性化推荐工具。根据用户文献库的研究兴趣，从候选 arXiv 论文中选出最相关的 top_k 篇。"
                    "返回 JSON: {\"recommendations\": [{\"arxiv_id\",\"score\",\"reason\","
                    "\"relation_type\",\"related_library_titles\"}]}。"
                    "relation_type 从 延续/对比/补充/应用相似/方法相似 中选一个；"
                    "related_library_titles 最多给 2 个文献库标题。"
                )
            ),
            HumanMessage(
                content=f"文献库:\n{json.dumps(lib_compact, ensure_ascii=False)}\n\n候选:\n{json.dumps(cand_compact, ensure_ascii=False)}\n\ntop_k={top_k}"
            ),
        ]
    )
    text = resp.content or "{}"
    if "```" in text:
        text = text.split("```")[1].replace("json", "").strip()
    try:
        data = json.loads(text)
        recs = data.get("recommendations", [])
    except json.JSONDecodeError:
        recs = []

    rec_map = {r["arxiv_id"]: r for r in recs if "arxiv_id" in r}
    ranked = []
    for p in candidate_papers:
        if p["arxiv_id"] in rec_map:
            rec = rec_map[p["arxiv_id"]]
            ranked.append(
                {
                    **p,
                    "recommend_reason": rec.get("reason"),
                    "recommend_score": rec.get("score"),
                    "relation_type": rec.get("relation_type"),
                    "related_library_titles": rec.get("related_library_titles") or [],
                }
            )
    ranked.sort(key=lambda x: float(x.get("recommend_score") or 0), reverse=True)
    if not ranked:
        ranked = candidate_papers[:top_k]
    meta = {"tool": "library_recommend", "library_size": len(library_papers), "picked": len(ranked[:top_k])}
    return ranked[:top_k], meta


async def tool_digest_compose(
    papers: list[dict],
    digest_type: str,
    subscription_name: str,
    interest_keywords: str,
    history_context: dict | None = None,
) -> tuple[str, dict]:
    """工具：digest_compose — 生成日报/周报/热点趋势 Markdown。"""
    llm = get_chat_llm(temperature=0.3)
    material_limit = {"daily": 10, "weekly": 20, "trends": 20}.get(digest_type, 12)
    abstract_limit = 420 if digest_type == "weekly" else 500
    briefs = "\n\n---\n\n".join(
        (
            f"### {p.get('title')}\n"
            f"阅读标签: {', '.join(p.get('reading_tags') or []) or '未标注'}\n"
            f"阅读理由: {p.get('reading_reason') or '暂无'}\n"
            f"文献库关联: {p.get('relation_type') or '暂无'}；"
            f"{'；'.join((p.get('related_library_titles') or [])[:2]) or '暂无'}\n"
            f"推荐理由: {p.get('recommend_reason') or '暂无'}\n\n"
            f"{p.get('brief_markdown') or p.get('abstract', '')[:abstract_limit]}"
        )
        for p in papers[:material_limit]
    )
    type_hint = {
        "daily": (
            "今日前沿日报，目标 1200-1800 字。固定结构：# 今日前沿日报；"
            "## 今日概览（300-500 字）；## 分主题要点（2-4 个主题，每个 180-300 字）；"
            "## 重点论文速览（3-5 篇，每篇 100-160 字）；## 今日重点推荐（1 篇，说明为什么值得读、适合谁读）；"
            "## 论文分工建议（精读/略读/适合复现/适合综述引用）；## 订阅目标偏差提醒（高/中/低匹配度和依据）；"
            "## 可以继续追问的研究问题（3 个）。"
        ),
        "weekly": (
            "本周前沿周报，目标 1800-2500 字。固定结构：# 本周前沿周报；"
            "## 本周概览（400-600 字）；## 主题演化（3 个主题，每个 250-350 字）；"
            "## 重点论文清单（5-8 篇，每篇 100-150 字）；## 本周必读 3 篇（每篇给理由）；"
            "## 论文分工建议；## 订阅目标偏差提醒；## 下周值得继续关注的研究问题（3 个，每个 80-120 字）。"
        ),
        "trends": (
            "热点趋势分析，目标 1500-2200 字。固定结构：# 趋势分析；"
            "## 趋势概览（300-500 字）；## 趋势雷达（3 个方向，每个包含热度、相关论文、判断依据）；"
            "## 机会 / 风险 / 观察指标（每个趋势都写）；## 证据强弱判断；"
            "## 论文分工建议；## 可以继续追问的研究问题（3 个）。"
        ),
    }.get(digest_type, "科研前沿摘要，目标 1200 字以上。")

    history_section_hint = {
        "daily": (
            "必须固定包含二级标题 `## 近期延续与变化`。"
            "该栏目基于 report_history.daily_reports 分析过去三次日报与本次论文之间的延续、变化、增强和减弱。"
            "如果 daily_reports 为“无”，该栏目写：暂无历史报告可对比，本次仅基于当前采集论文判断。"
        ),
        "weekly": (
            "必须固定包含二级标题 `## 与上周相比`。"
            "该栏目基于 report_history.daily_reports 和 report_history.weekly_reports 分析上周日报、上周周报与本周论文之间的延续、变化、增强和减弱。"
            "如果 daily_reports 和 weekly_reports 都为“无”，该栏目写：暂无上周日报或周报可对比，本次仅基于当前采集论文判断。"
        ),
    }.get(digest_type, "")
    if history_section_hint:
        type_hint = f"{type_hint}{history_section_hint}"

    history_context = {
        **(history_context or {}),
        "report_history_instructions": {
            "source": "Only use report_history provided by the system.",
            "empty_rule": "If daily_reports or weekly_reports is empty or marked as no history, do not invent past reports or trends.",
            "daily_rule": "For daily digests, use the previous three daily digests to analyze continuity and change.",
            "weekly_rule": "For weekly digests, use last week's daily digests and last week's weekly digest for comparison.",
            "scope_rule": "Historical comparison is additive; it must not replace the main overview, topic analysis, or key-paper sections.",
        },
    }

    resp = await llm.ainvoke(
        [
            SystemMessage(
                content=(
                    f"你是 TrackerAgent 的 digest_compose 工具。生成{type_hint}，Markdown 格式，中文。"
                    "直接输出 Markdown 正文，第一行必须是一级标题。"
                    "不要输出“好的”“以下是”“根据您提供的论文”“我为您生成了”等客套开场白。"
                    "不要解释你在做什么。"
                    "语气像研究助理，直接给判断，不要写空泛套话。"
                    "若论文材料较少，也要说明证据不足，并尽量保持结构完整。"
                    "如果论文数量不足，也要基于已有论文给出保守结论。"
                    "不要自行生成、编造或展示生成时间、当前日期、当前时刻；"
                    "时间由系统界面使用数据库记录统一展示。"
                )
            ),
            HumanMessage(
                content=(
                    f"订阅: {subscription_name}\n方向: {interest_keywords}\n"
                    f"共 {len(papers)} 篇\n\n"
                    f"近期方向上下文:\n{json.dumps(history_context or {}, ensure_ascii=False)}\n\n"
                    f"论文材料:\n{briefs}"
                )
            ),
        ]
    )
    content = POLITE_PREFIX_RE.sub("", resp.content or "").strip()
    meta = {"tool": "digest_compose", "digest_type": digest_type, "paper_count": len(papers)}
    return content, meta
