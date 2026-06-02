from __future__ import annotations

import json
import re
from typing import Any

from langchain_core.messages import HumanMessage, SystemMessage

from app.core.config import get_settings
from app.core.llm import get_chat_llm


ARXIV_CATEGORY_OPTIONS = {
    "cs": "计算机科学(Computer Science)",
    "econ": "经济学(Economics)",
    "eess": "电气工程与系统科学(Electrical Engineering and Systems Science)",
    "math": "数学(Mathematics)",
    "physics": "物理(Physics)",
    "q-bio": "定量生物学(Quantitative Biology)",
    "q-fin": "定量金融(Quantitative Finance)",
    "stat": "统计学(Statistics)",
}

MAX_QUERY_TERMS = 2
MAX_TERM_WORDS = 8
MAX_QUERY_CHARS = 180
TERM_SPLIT_RE = re.compile(r"[,，;\n\r]+")
CONTROL_CHARS_RE = re.compile(r"[\x00-\x1f\x7f]+")
FORBIDDEN_QUERY_RE = re.compile(r"\b(AND|OR|NOT|cat)\b|[()\"']", re.IGNORECASE)


def normalize_arxiv_category(value: str | None) -> tuple[str, str]:
    category = (value or "").strip()
    if category not in ARXIV_CATEGORY_OPTIONS:
        allowed = "、".join(ARXIV_CATEGORY_OPTIONS.values())
        raise ValueError(f"不支持的 arXiv 大领域，请选择：{allowed}")
    return category, ARXIV_CATEGORY_OPTIONS[category]


def subscription_search_query(sub: Any) -> str:
    return (getattr(sub, "search_query", None) or getattr(sub, "user_query", None) or sub.keywords or "").strip()


def _json_from_llm_text(text: str) -> dict:
    raw = (text or "").strip()
    if raw.startswith("```"):
        raw = raw.strip("`")
        if raw.lower().startswith("json"):
            raw = raw[4:].strip()
    return json.loads(raw)


def _clean_query_term(value: str) -> str:
    term = CONTROL_CHARS_RE.sub(" ", str(value or ""))
    term = FORBIDDEN_QUERY_RE.sub(" ", term)
    term = " ".join(term.strip().split())
    if not term:
        return ""
    words = term.split()
    if len(words) > MAX_TERM_WORDS:
        term = " ".join(words[:MAX_TERM_WORDS])
    return term[:80].strip(" ,，;")


def normalize_search_terms(*sources: Any) -> tuple[list[str], bool]:
    terms: list[str] = []
    seen: set[str] = set()
    trimmed = False

    for source in sources:
        if source is None:
            continue
        values = source if isinstance(source, list) else TERM_SPLIT_RE.split(str(source))
        for value in values:
            term = _clean_query_term(str(value))
            if not term:
                continue
            key = term.lower()
            if key in seen:
                trimmed = True
                continue
            seen.add(key)
            terms.append(term)
            if len(terms) >= MAX_QUERY_TERMS:
                trimmed = True
                break
        if len(terms) >= MAX_QUERY_TERMS:
            break

    query = ", ".join(terms)
    while len(query) > MAX_QUERY_CHARS and terms:
        trimmed = True
        terms[-1] = terms[-1][: max(1, len(terms[-1]) - (len(query) - MAX_QUERY_CHARS))].strip(" ,，;")
        if not terms[-1]:
            terms.pop()
        query = ", ".join(terms)
    return terms, trimmed


def _fallback_strategy(user_query: str, reason: str) -> dict:
    terms, trimmed = normalize_search_terms(user_query)
    if not terms and user_query:
        terms = [_clean_query_term(user_query[:MAX_QUERY_CHARS])]
    arxiv_query = ", ".join(t for t in terms if t)
    return {
        "status": "fallback",
        "reason": reason,
        "intent": user_query,
        "include_terms": terms,
        "exclude_terms": [],
        "arxiv_query": arxiv_query,
        "trimmed": trimmed,
    }


async def generate_subscription_strategy(
    *,
    name: str,
    arxiv_category: str,
    arxiv_category_label: str,
    user_query: str,
) -> tuple[str, dict]:
    query = user_query.strip()
    settings = get_settings()
    if not settings.llm_api_key:
        strategy = _fallback_strategy(query, "llm_not_configured")
        return strategy["arxiv_query"], strategy

    try:
        llm = get_chat_llm(temperature=0.1)
        resp = await llm.ainvoke(
            [
                SystemMessage(
                    content=(
                        "你是 arXiv 前沿跟踪的检索策略助手，不是翻译助手。"
                        "你只生成检索短语，不生成 arXiv 复杂检索式。"
                        "后端会负责把两个短语拼成 OR 查询，所以你禁止输出 AND、OR、NOT、cat、括号和引号。"
                        "只输出 JSON，不要输出 Markdown。"
                    )
                ),
                HumanMessage(
                    content=(
                        f"订阅名称：{name}\n"
                        f"用户选择的大领域：{arxiv_category_label} ({arxiv_category})\n"
                        f"用户研究方向：{query}\n\n"
                        "请生成 2 个互补的英文 arXiv 检索短语：\n"
                        "1. 第一个短语覆盖核心主题。\n"
                        "2. 第二个短语覆盖相关技术、应用方向或学术社区常用替代表达。\n"
                        "3. 短语应该像论文标题、摘要、关键词中会出现的标准英文术语，而不是中文直译。\n"
                        "4. 每个短语 2-8 个英文词，不能包含中文。\n"
                        "5. 不要输出 OR/AND/NOT/cat/括号/引号/分类。\n\n"
                        "输出格式："
                        '{"intent":"一句话说明检索意图",'
                        '"include_terms":["first arXiv search phrase","second complementary arXiv search phrase"],'
                        '"exclude_terms":[],"arxiv_query":"first arXiv search phrase, second complementary arXiv search phrase"}'
                    )
                ),
            ]
        )
        data = _json_from_llm_text(getattr(resp, "content", "") or "")
        raw_terms = data.get("include_terms", [])
        terms, trimmed = normalize_search_terms(data.get("arxiv_query"), raw_terms, query)
        search_query = ", ".join(terms) if terms else query[:MAX_QUERY_CHARS]
        data = {
            "status": "generated",
            "intent": str(data.get("intent") or query),
            "include_terms": terms,
            "exclude_terms": [str(x).strip() for x in data.get("exclude_terms", []) if str(x).strip()],
            "arxiv_query": search_query,
            "trimmed": trimmed,
        }
        return search_query, data
    except Exception as exc:
        strategy = _fallback_strategy(query, f"llm_failed: {exc}")
        return strategy["arxiv_query"], strategy
