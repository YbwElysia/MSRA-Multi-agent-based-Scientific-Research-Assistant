"""
专家 Agent 接管会话后的续聊逻辑
ybw [2026-05-27]: Handoff 后由 active_agent 回答追问；可识别新任务或释放回 Main
"""

from __future__ import annotations

import re

from langchain_core.messages import AIMessage, HumanMessage, SystemMessage

from app.agents import main_agent
from app.agents.specialist_dispatch import display_name, execute_specialist, wants_fresh_run
from app.core.llm import get_chat_llm
from app.models.entities import Conversation

_RELEASE_RE = re.compile(r"(返回主助手|回到主对话|退出专家|交给主|/MainAgent|/main)", re.I)
_EXPORT_PPTX_RE = re.compile(r"(导出|下载|保存).{0,8}(pptx?|幻灯片)|pptx", re.I)

SPECIALIST_PROMPTS = {
    "TrackerAgent": """你是 TrackerAgent（前沿跟踪专家）。用户已在你负责的前沿日报/跟踪上下文中。
根据已有日报或跟踪结果回答追问；若用户要求重新生成日报/周报，说明需要重新运行任务。
语气专业简洁。若问题与前沿跟踪无关，建议用户说「返回主助手」。""",
    "ReaderAgent": """你是 ReaderAgent（文献理解专家）。基于已处理的论文内容与上下文回答。
可进行理解补充、实现细节、RAG 式解释。若需全新任务且超出阅读范围，建议返回主助手。""",
    "BuilderAgent": """你是 BuilderAgent（内容生成专家）。围绕已生成的代码骨架或汇报材料回答修改意见与补充要求。""",
    "LibrarianAgent": """你是 LibrarianAgent（资料管理专家）。围绕论文下载、文件路径、BibTeX 等问题回答。""",
}


def wants_release_to_main(message: str) -> bool:
    return bool(_RELEASE_RE.search(message))


def wants_export_pptx(message: str) -> bool:
    return bool(_EXPORT_PPTX_RE.search(message))


async def specialist_followup(
    db,
    conv: Conversation,
    user_message: str,
    history: list[dict],
    *,
    paper_text: str | None,
    paper_title: str | None,
) -> tuple[str, dict | None, bool]:
    """
    返回 (reply, meta, still_active)。
    still_active=False 表示应释放回 MainAgent。
    """
    active = conv.active_agent or "MainAgent"
    if active == "MainAgent":
        return "", None, False

    # 同专家的新任务 / 明确要求重做 → 再次 execute_specialist（真调服务）
    intent = main_agent.detect_intent(user_message)
    if active == "BuilderAgent" and wants_export_pptx(user_message):
        # 导出诉求默认仍由 Builder slides 流程处理（可触发 export_pptx）
        intent = ("builder", "slides")
    if intent and display_name(intent) == active:
        stored = (conv.handoff_meta or {}).get("intent")
        stored_tuple = tuple(stored) if isinstance(stored, list) and len(stored) == 2 else None
        rerun = (
            active == "TrackerAgent"
            or wants_fresh_run(user_message)
            or wants_export_pptx(user_message)
            or stored_tuple is None
            or intent != stored_tuple
        )
        if rerun:
            reply, _, meta = await execute_specialist(
                db, intent, user_message, conv=conv, paper_text=paper_text, paper_title=paper_title
            )
            meta = {**(meta or {}), "intent": list(intent), "refreshed": True}
            conv.handoff_meta = {
                **(conv.handoff_meta or {}),
                **(meta or {}),
                "last_reply_preview": reply[:1500],
            }
            return reply, meta, True

    # 明显跨域 → 建议回 Main（下轮由 orchestrator 处理）
    if intent and display_name(intent) != active:
        other = display_name(intent)
        return (
            f"这个问题更适合 **{other}**。请说「返回主助手」，我会请 MainAgent 为您转接。",
            {"suggest_handoff": other},
            True,
        )

    system = SPECIALIST_PROMPTS.get(active, f"你是 {active}，继续完成当前会话中的专业问答。")
    preview = (conv.handoff_meta or {}).get("last_reply_preview", "")
    if preview:
        system += f"\n\n【上次交付内容摘要】\n{preview[:4000]}"

    llm = get_chat_llm(temperature=0.3)
    messages = [SystemMessage(content=system)]
    for msg in history[-20:]:
        if msg["role"] == "user":
            messages.append(HumanMessage(content=msg["content"]))
        elif msg["role"] == "assistant":
            messages.append(AIMessage(content=msg["content"][:2000]))
    messages.append(HumanMessage(content=user_message))

    try:
        resp = await llm.ainvoke(messages)
        reply = resp.content or "（暂无回复）"
    except Exception as e:
        reply = f"⚠️ {active} 暂时无法回复：{e}"

    return reply, {"followup": True}, True
