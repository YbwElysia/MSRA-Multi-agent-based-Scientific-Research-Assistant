"""
MainAgent — 全局对话入口（PM Agent）
ybw [2026-05-23]: 新建此文件。
职责：
  1. 理解用户自然语言意图
  2. 维护多轮对话历史
  3. 决策是否需要路由到专家 Agent（Reader/Builder/Librarian）
  4. 汇总专家结果并以自然语言返回给用户

路由规则（关键词意图识别，无需 tool-calling 支持）：
  - "分析/理解/解读/介绍 + 论文"   → ReaderAgent.understand()
  - "提取/复现/实现"                → ReaderAgent.extract_impl()
  - "生成代码/代码框架"             → BuilderAgent.generate_code()
  - "PPT/幻灯片/汇报"              → BuilderAgent.generate_slides()
  - "下载/获取 + arXiv"             → LibrarianAgent.download()
  - 其余问题                         → MainAgent 自行回答（通用 RAG 或 LLM）
"""

import json
import re
from typing import AsyncGenerator

from langchain_core.messages import HumanMessage, SystemMessage

from app.core.llm import get_chat_llm

# ybw [2026-05-23]: 主 Agent 系统提示词，明确其 PM 角色和可用工具清单
MAIN_SYSTEM_PROMPT = """你是「科研文献智能」系统的核心对话助手（MainAgent）。
你擅长科研文献领域，能够回答用户关于论文、研究方法、技术细节的各类问题。

你可以调用以下专家能力（在回答前先判断是否需要）：
- [reader:understand]  深度理解一篇论文（需要提供论文内容）
- [reader:extract]     提取论文实现要点（需要提供论文内容）
- [builder:code]       根据实现要点生成代码框架
- [builder:slides]     生成 PPT / 汇报材料
- [librarian:download] 下载 arXiv 论文（需要 arXiv ID）

当用户请求涉及以上专业能力时，在回复中以 JSON 格式声明调用意图：
<agent_call>{"agent": "reader", "action": "understand", "reason": "用户要求分析论文"}</agent_call>

若不需要专家，直接用中文回答即可，保持专业、简洁、有洞察力的风格。"""


# ybw [2026-05-23]: 意图路由正则表达式，避免依赖 tool-calling API
_INTENT_PATTERNS = [
    (re.compile(r"(分析|理解|解读|总结|介绍).{0,10}(论文|这篇|该论文)"), "reader", "understand"),
    (re.compile(r"(提取|复现|实现|代码要点|关键步骤)"), "reader", "extract"),
    (re.compile(r"(生成代码|代码框架|代码骨架|写代码|实现代码)"), "builder", "code"),
    (re.compile(r"(PPT|幻灯片|汇报材料|演讲稿|讲解视频)"), "builder", "slides"),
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
) -> str:
    """
    ybw [2026-05-23]: 非流式版本，返回完整回复字符串（供 API 批处理使用）。
    """
    llm = get_chat_llm()

    system_content = MAIN_SYSTEM_PROMPT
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


def extract_agent_call(response_text: str) -> dict | None:
    """
    ybw [2026-05-23]: 从 LLM 回复中解析 <agent_call>{...}</agent_call> 声明。
    返回 {"agent": ..., "action": ..., "reason": ...} 或 None。
    """
    match = re.search(r"<agent_call>(.*?)</agent_call>", response_text, re.DOTALL)
    if not match:
        return None
    try:
        return json.loads(match.group(1).strip())
    except json.JSONDecodeError:
        return None
