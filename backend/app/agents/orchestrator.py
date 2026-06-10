"""
Orchestrator + Handoff — MainAgent 用 LLM 选专家，可见交接，专家接管会话
ybw [2026-05-27]: 新建
"""

from __future__ import annotations

import json
import re
from dataclasses import dataclass
from typing import Any

from langchain_core.messages import AIMessage, HumanMessage, SystemMessage

from app.agents import main_agent
from app.agents.specialist_chat import specialist_followup, wants_release_to_main
from app.agents.paper_resolve import resolve_paper_for_conversation, search_papers_tool
from app.agents.specialist_dispatch import display_name, execute_specialist
from app.core.llm import get_chat_llm
from app.models.entities import Conversation
from app.services.memory_service import memory_context

# ybw [2026-05-27]: LLM 路由 JSON schema（OpenAI 兼容，不依赖 function calling API）
ORCHESTRATOR_PROMPT = """你是 MainAgent，科研文献智能系统的编排者（Orchestrator）。
根据用户最新消息，决定由自己回答还是移交给专家 Agent。

可用专家（agent + action）：
- tracker + daily      今日前沿日报 / 大模型日报 / 每日简报
- tracker + weekly     周报
- tracker + trends     热点趋势
- tracker + feed       列出已跟踪论文
- tracker + fetch_only 仅采集 arXiv 不生成日报
- reader + understand  深度理解论文（需已绑定论文）
- reader + extract     提取实现要点
- reader + rag         基于论文 RAG 问答
- builder + code       生成代码骨架
- builder + slides     生成 PPT / 汇报
- librarian + download   下载 arXiv PDF（需 ID 或链接）

规则：
1. 需要专家能力时 decision=handoff，并写 handoff_message（中文，一句话说明转交谁、做什么）
2. handoff_message 不要假装已在生成文件、不要承诺 pptx 下载链接（实际由系统执行后再返回结果）
3. 一般聊天、概念解释、无需工具时 decision=answer
4. 只输出 JSON，不要 markdown 围栏

格式：
{"decision":"handoff"|"answer","agent":"tracker"|"reader"|"builder"|"librarian"|null,"action":"daily"|...|null,"handoff_message":"...","reason":"..."}"""


@dataclass
class RoutePlan:
    decision: str  # handoff | answer
    agent: str | None
    action: str | None
    handoff_message: str
    reason: str

    @property
    def intent(self) -> tuple[str, str] | None:
        if self.decision != "handoff" or not self.agent or not self.action:
            return None
        return self.agent, self.action


def _parse_plan(raw: str) -> RoutePlan | None:
    text = (raw or "").strip()
    if text.startswith("```"):
        lines = text.split("\n")
        text = "\n".join(lines[1:-1] if lines[-1].strip() == "```" else lines[1:])
    try:
        data = json.loads(text)
    except json.JSONDecodeError:
        m = re.search(r"\{.*\}", text, re.DOTALL)
        if not m:
            return None
        try:
            data = json.loads(m.group(0))
        except json.JSONDecodeError:
            return None
    decision = (data.get("decision") or "answer").strip().lower()
    return RoutePlan(
        decision=decision,
        agent=data.get("agent"),
        action=data.get("action"),
        handoff_message=(data.get("handoff_message") or "").strip(),
        reason=(data.get("reason") or "").strip(),
    )


async def plan_route(
    user_message: str,
    history: list[dict],
    *,
    active_agent: str | None,
    has_paper: bool,
    long_term_memory: str | None = None,
) -> RoutePlan:
    """LLM 选路；失败时回退正则。"""
    llm = get_chat_llm(temperature=0.1)
    context = f"当前会话主控 Agent：{active_agent or 'MainAgent'}\n是否已绑定论文：{'是' if has_paper else '否'}"
    messages = [
        SystemMessage(content=ORCHESTRATOR_PROMPT + "\n\n" + context),
    ]
    if long_term_memory:
        messages.append(SystemMessage(content=long_term_memory))
    for msg in history[-12:]:
        if msg["role"] == "user":
            messages.append(HumanMessage(content=msg["content"]))
        elif msg["role"] == "assistant":
            messages.append(AIMessage(content=msg["content"][:2000]))
    messages.append(HumanMessage(content=user_message))

    try:
        resp = await llm.ainvoke(messages)
        plan = _parse_plan(resp.content or "")
        if plan and (plan.decision == "answer" or plan.intent):
            if plan.decision == "handoff" and not plan.handoff_message:
                plan.handoff_message = _default_handoff_message(plan.intent)
            return plan
    except Exception:
        pass

    intent = main_agent.detect_intent(user_message)
    if intent:
        return RoutePlan(
            decision="handoff",
            agent=intent[0],
            action=intent[1],
            handoff_message=_default_handoff_message(intent),
            reason="关键词路由回退",
        )
    return RoutePlan(decision="answer", agent=None, action=None, handoff_message="", reason="默认 Main 回答")


def _default_handoff_message(intent: tuple[str, str] | None) -> str:
    if not intent:
        return "正在为您处理…"
    name = display_name(intent)
    labels = {
        ("tracker", "daily"): "今日前沿日报",
        ("tracker", "weekly"): "周报",
        ("tracker", "trends"): "热点趋势",
        ("tracker", "feed"): "前沿论文列表",
        ("reader", "understand"): "论文深度理解",
        ("reader", "extract"): "实现要点提取",
        ("reader", "rag"): "论文 RAG 问答",
        ("builder", "code"): "代码骨架生成",
        ("builder", "slides"): "汇报材料生成",
        ("librarian", "download"): "论文下载",
    }
    task = labels.get(intent, "专项任务")
    return f"这个任务更适合 **{name}**（{task}）。正在把对话交给他，请稍候…"


def _may_need_paper_context(user_message: str) -> bool:
    intent = main_agent.detect_intent(user_message)
    if intent:
        return intent[0] in ("reader", "builder")
    return bool(re.search(r"(论文|文献|这篇|该论文|PPT|幻灯片|汇报|代码|复现|实现|RAG)", user_message, re.I))


@dataclass
class TurnResult:
    handoff_notice: str | None
    handoff_notice_agent: str
    reply: str
    reply_agent: str
    meta: dict | None
    active_agent: str
    handoff_meta: dict | None


async def handle_conversation_turn(
    db,
    conv: Conversation,
    user_message: str,
    history: list[dict],
    *,
    paper_text: str | None,
    paper_title: str | None,
) -> TurnResult:
    """
    Orchestrator + Handoff 主流程：
    - 若已 handoff 到专家 → 专家续聊或释放回 Main
    - 否则 Main LLM 选路 → handoff 或自答
    """
    active = conv.active_agent or "MainAgent"
    long_term_memory = await memory_context(db, user_message)

    if wants_release_to_main(user_message):
        return TurnResult(
            handoff_notice=None,
            handoff_notice_agent="MainAgent",
            reply="已交回 **MainAgent**，我可以继续帮您协调其他任务。",
            reply_agent="MainAgent",
            meta={"released": True},
            active_agent="MainAgent",
            handoff_meta=None,
        )

    if active != "MainAgent":
        reply, meta, still_active = await specialist_followup(
            db,
            conv,
            user_message,
            history,
            paper_text=paper_text,
            paper_title=paper_title,
        )
        return TurnResult(
            handoff_notice=None,
            handoff_notice_agent="MainAgent",
            reply=reply,
            reply_agent=active if still_active else "MainAgent",
            meta=meta,
            active_agent=active if still_active else "MainAgent",
            handoff_meta=conv.handoff_meta if still_active else None,
        )

    # 只有 Reader/Builder 这类需要论文上下文的请求，才预查文献库。
    lib_match = (
        bool(await search_papers_tool(db, user_message, limit=5))
        if not conv.paper_id and _may_need_paper_context(user_message)
        else False
    )
    plan = await plan_route(
        user_message,
        history,
        active_agent=active,
        has_paper=bool(conv.paper_id or paper_text or lib_match),
        long_term_memory=long_term_memory,
    )

    if plan.decision == "handoff" and plan.intent:
        intent = plan.intent
        specialist_name = display_name(intent)
        handoff_msg = plan.handoff_message or _default_handoff_message(intent)
        # 避免 LLM 交接语过长、虚假承诺；统一用简短默认话术
        if len(handoff_msg) > 120 or "pptx" in handoff_msg.lower() or "下载" in handoff_msg:
            handoff_msg = _default_handoff_message(intent)

        # Reader/Builder 需论文：先检索文献库，失败则不要发「假交接」
        if intent[0] in ("reader", "builder") and not conv.paper_id and not (paper_text or "").strip():
            _, resolve_err = await resolve_paper_for_conversation(db, conv, user_message)
            if resolve_err:
                return TurnResult(
                    handoff_notice=None,
                    handoff_notice_agent="MainAgent",
                    reply=resolve_err,
                    reply_agent="MainAgent",
                    meta={"intent": list(intent), "error": "paper_resolve_failed"},
                    active_agent="MainAgent",
                    handoff_meta=None,
                )

        try:
            reply, executed_by, meta = await execute_specialist(
                db,
                intent,
                user_message,
                conv=conv,
                paper_text=paper_text,
                paper_title=paper_title,
            )
        except Exception as e:
            return TurnResult(
                handoff_notice=None,
                handoff_notice_agent="MainAgent",
                reply=f"⚠️ {specialist_name} 执行失败：{e}",
                reply_agent="MainAgent",
                meta={"intent": list(intent), "error": str(e)},
                active_agent="MainAgent",
                handoff_meta=None,
            )

        meta = meta or {}
        executed_by = executed_by or specialist_name
        # 执行失败或未真正交付时保持 MainAgent 主控
        if executed_by == "MainAgent" or meta.get("error"):
            return TurnResult(
                handoff_notice=None,
                handoff_notice_agent="MainAgent",
                reply=reply,
                reply_agent="MainAgent",
                meta={**meta, "intent": list(intent)},
                active_agent="MainAgent",
                handoff_meta=None,
            )

        handoff_meta: dict[str, Any] = {
            "intent": list(intent),
            "agent": intent[0],
            "action": intent[1],
            **meta,
            "last_reply_preview": reply[:1500],
        }

        return TurnResult(
            handoff_notice=handoff_msg,
            handoff_notice_agent="MainAgent",
            reply=reply,
            reply_agent=executed_by,
            meta=meta,
            active_agent=executed_by,
            handoff_meta=handoff_meta,
        )

    try:
        answer = await main_agent.chat_sync(
            user_message=user_message,
            history=history,
            paper_text=paper_text,
            paper_title=paper_title,
            long_term_memory=long_term_memory,
        )
    except Exception as e:
        answer = f"⚠️ 服务暂时不可用：{e}\n\n请检查大模型 API 配置。"
    return TurnResult(
        handoff_notice=None,
        handoff_notice_agent="MainAgent",
        reply=answer,
        reply_agent="MainAgent",
        meta=None,
        active_agent="MainAgent",
        handoff_meta=None,
    )
