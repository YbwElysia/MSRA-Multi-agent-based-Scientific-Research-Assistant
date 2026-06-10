"""
MainAgent — 全局对话入口（PM Agent）
ybw [2026-05-23]: 新建此文件。
职责：
  1. 理解用户自然语言意图
  2. 维护多轮对话历史
  3. 与 Orchestrator 配合：对话 API 根据意图真调 Tracker/Reader/Builder/Librarian
  4. 一般概念问答由 MainAgent 直接 LLM 回答

关键词回退路由（见 detect_intent）覆盖 Tracker / Reader / Builder / Librarian 各能力。
"""

import re
from typing import AsyncGenerator

from langchain_core.messages import HumanMessage, SystemMessage

from app.core.llm import get_chat_llm

# ybw [2026-05-23]: 主 Agent 系统提示词，明确其 PM 角色和可用工具清单
MAIN_SYSTEM_PROMPT = """你是「科研文献智能」系统的核心对话助手（MainAgent）。
你擅长科研文献领域，能够回答用户关于论文、研究方法、技术细节的各类问题。

系统会通过 Orchestrator 将任务交给以下专家（对话 API 会自动执行，你只需在一般问答时直接回答）：
- TrackerAgent：前沿日报、周报、热点、论文列表、arXiv 采集
- ReaderAgent：论文理解、实现提取、RAG 问答（需绑定论文）
- BuilderAgent：代码骨架、汇报材料
- LibrarianAgent：下载 arXiv PDF

若不需要专家，直接用中文回答即可，保持专业、简洁、有洞察力的风格。"""


# ybw [2026-05-23]: 意图路由正则表达式，避免依赖 tool-calling API
# ybw [2026-05-27]: 补充 TrackerAgent 关键词（Orchestrator LLM 失败时的回退）
_INTENT_PATTERNS = [
    (re.compile(r"(周报)"), "tracker", "weekly"),
    (re.compile(r"(热点|趋势分析|研究趋势)"), "tracker", "trends"),
    (re.compile(r"(跟踪列表|已跟踪|前沿列表|列出.{0,8}跟踪)"), "tracker", "feed"),
    (re.compile(r"(仅采集|只采集|只拉取|只抓)"), "tracker", "fetch_only"),
    (re.compile(r"(前沿日报|大模型.{0,8}(日报|动态)|今日.{0,6}(简报|摘要|前沿)|生成.{0,4}日报)"), "tracker", "daily"),
    (re.compile(r"(分析|理解|解读|总结|介绍).{0,10}(论文|这篇|该论文)"), "reader", "understand"),
    (re.compile(r"(提取|复现|实现|代码要点|关键步骤)"), "reader", "extract"),
    (re.compile(r"(RAG|检索问答|基于论文).{0,10}(问|答|查询)"), "reader", "rag"),
    (re.compile(r"(生成代码|代码框架|代码骨架|写代码|实现代码)"), "builder", "code"),
    (re.compile(r"(PPT|幻灯片|汇报材料|演讲稿|讲解视频|pptx?)", re.IGNORECASE), "builder", "slides"),
    (re.compile(r"(生成|做|写|制作).{0,12}(PPT|幻灯片|汇报)", re.IGNORECASE), "builder", "slides"),
    (re.compile(r"为([A-Za-z][A-Za-z0-9_-]{2,30})(?:生成|制作|做|写).{0,6}(?:PPT|幻灯片|汇报)?", re.I), "builder", "slides"),
    (re.compile(r"(下载|获取).{0,10}(论文|arxiv|arXiv|pdf)", re.IGNORECASE), "librarian", "download"),
]


def detect_intent(user_message: str) -> tuple[str, str] | None:
    """
    ybw [2026-05-23]: 关键词意图识别，返回 (agent, action) 或 None（无需路由）。
    使用正则而非 LLM 降低延迟和 token 消耗。
    """
    for pattern, agent, action in _INTENT_PATTERNS:
        if pattern.search(user_message):
            return agent, action
    return None


async def chat(
    user_message: str,
    history: list[dict],
    paper_text: str | None = None,
    paper_title: str | None = None,
    long_term_memory: str | None = None,
) -> AsyncGenerator[str, None]:
    """
    ybw [2026-05-23]: 核心对话方法，支持流式输出。
    参数：
        user_message: 用户本轮输入
        history: 历史消息列表 [{"role": "user"/"assistant", "content": "..."}]
        paper_text: 当前关联论文的文本（可选，用于 RAG 上下文）
        paper_title: 当前关联论文的标题（可选）
    返回：
        异步生成器，逐 token 产生回复文本
    """
    llm = get_chat_llm(streaming=True)

    # 构建消息列表
    system_content = MAIN_SYSTEM_PROMPT
    if long_term_memory:
        system_content += f"\n\n{long_term_memory}"
    if paper_text:
        title_hint = f"（《{paper_title}》）" if paper_title else ""
        truncated = paper_text[:20000]
        system_content += f"\n\n当前上下文论文{title_hint}内容（供参考）：\n\n{truncated}"

    messages = [SystemMessage(content=system_content)]
    # 注入历史（最多保留最近 20 轮，避免 token 超限）
    for msg in history[-40:]:
        if msg["role"] == "user":
            messages.append(HumanMessage(content=msg["content"]))
        elif msg["role"] == "assistant":
            from langchain_core.messages import AIMessage
            messages.append(AIMessage(content=msg["content"]))

    messages.append(HumanMessage(content=user_message))

    # 流式调用 LLM
    full_response = ""
    async for chunk in llm.astream(messages):
        token = chunk.content
        if token:
            full_response += token
            yield token

    return


async def chat_sync(
    user_message: str,
    history: list[dict],
    paper_text: str | None = None,
    paper_title: str | None = None,
    long_term_memory: str | None = None,
) -> str:
    """
    ybw [2026-05-23]: 非流式版本，返回完整回复字符串（供 API 批处理使用）。
    """
    llm = get_chat_llm()

    system_content = MAIN_SYSTEM_PROMPT
    if long_term_memory:
        system_content += f"\n\n{long_term_memory}"
    if paper_text:
        title_hint = f"（《{paper_title}》）" if paper_title else ""
        truncated = paper_text[:20000]
        system_content += f"\n\n当前上下文论文{title_hint}内容（供参考）：\n\n{truncated}"

    messages = [SystemMessage(content=system_content)]
    for msg in history[-40:]:
        if msg["role"] == "user":
            messages.append(HumanMessage(content=msg["content"]))
        elif msg["role"] == "assistant":
            from langchain_core.messages import AIMessage
            messages.append(AIMessage(content=msg["content"]))

    messages.append(HumanMessage(content=user_message))

    resp = await llm.ainvoke(messages)
    return resp.content or ""
