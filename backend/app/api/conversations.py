"""
对话管理 API — Orchestrator + Handoff 多轮对话入口
ybw [2026-05-23]: 新建。
ybw [2026-05-27]: MainAgent 显式交接并真调各专家（orchestrator + specialist_dispatch）。
"""

from datetime import datetime

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.agents.orchestrator import handle_conversation_turn
from app.core.database import get_db
from app.models.entities import Conversation, ConversationMessage, Paper
from app.services.memory_service import remember_from_user_message

router = APIRouter()


class ConversationCreate(BaseModel):
    title: str = "新对话"
    paper_id: int | None = None


class MessageOut(BaseModel):
    id: int
    role: str
    content: str
    agent_name: str | None
    meta: dict | None
    created_at: datetime

    class Config:
        from_attributes = True


class ConversationSummary(BaseModel):
    id: int
    title: str
    paper_id: int | None
    active_agent: str | None = "MainAgent"
    created_at: datetime
    updated_at: datetime

    class Config:
        from_attributes = True


class ConversationOut(BaseModel):
    id: int
    title: str
    paper_id: int | None
    active_agent: str | None = "MainAgent"
    created_at: datetime
    updated_at: datetime
    messages: list[MessageOut] = []

    class Config:
        from_attributes = True


class ChatRequest(BaseModel):
    message: str
    paper_text: str | None = None
    paper_title: str | None = None


class ChatResponse(BaseModel):
    reply: str
    agent_name: str
    conversation_id: int
    message_id: int
    meta: dict | None = None
    handoff_notice: str | None = None
    handoff_notice_id: int | None = None
    active_agent: str | None = None


async def _paper_context(
    db: AsyncSession,
    conv: Conversation,
    body: ChatRequest,
) -> tuple[str | None, str | None]:
    """优先请求体，其次会话绑定的 paper_id。"""
    if body.paper_text and body.paper_text.strip():
        return body.paper_text.strip(), (body.paper_title or "临时论文")
    if not conv.paper_id:
        return None, body.paper_title
    paper = await db.get(Paper, conv.paper_id)
    if not paper:
        return None, body.paper_title
    text = (paper.parsed_markdown or paper.abstract or "").strip()
    return (text or None), paper.title


@router.post("", response_model=ConversationSummary, status_code=201)
async def create_conversation(
    body: ConversationCreate,
    db: AsyncSession = Depends(get_db),
):
    conv = Conversation(title=body.title, paper_id=body.paper_id, active_agent="MainAgent")
    db.add(conv)
    await db.commit()
    await db.refresh(conv)
    return conv


@router.get("", response_model=list[ConversationSummary])
async def list_conversations(db: AsyncSession = Depends(get_db)):
    result = await db.execute(
        select(Conversation).order_by(Conversation.updated_at.desc())
    )
    return result.scalars().all()


@router.get("/{conv_id}", response_model=ConversationOut)
async def get_conversation(conv_id: int, db: AsyncSession = Depends(get_db)):
    result = await db.execute(
        select(Conversation)
        .options(selectinload(Conversation.messages))
        .where(Conversation.id == conv_id)
    )
    conv = result.scalar_one_or_none()
    if not conv:
        raise HTTPException(404, "对话不存在")
    return conv


@router.delete("/{conv_id}", status_code=204)
async def delete_conversation(conv_id: int, db: AsyncSession = Depends(get_db)):
    result = await db.execute(select(Conversation).where(Conversation.id == conv_id))
    conv = result.scalar_one_or_none()
    if not conv:
        raise HTTPException(404, "对话不存在")
    await db.delete(conv)
    await db.commit()


@router.post("/{conv_id}/chat", response_model=ChatResponse)
async def send_message(
    conv_id: int,
    body: ChatRequest,
    db: AsyncSession = Depends(get_db),
):
    result = await db.execute(
        select(Conversation)
        .options(selectinload(Conversation.messages))
        .where(Conversation.id == conv_id)
    )
    conv = result.scalar_one_or_none()
    if not conv:
        raise HTTPException(404, "对话不存在")

    history = [{"role": msg.role, "content": msg.content} for msg in conv.messages]
    paper_text, paper_title = await _paper_context(db, conv, body)

    user_msg = ConversationMessage(
        conversation_id=conv_id,
        role="user",
        content=body.message,
    )
    db.add(user_msg)
    await db.flush()
    await remember_from_user_message(
        db,
        conversation_id=conv_id,
        message_id=user_msg.id,
        message=body.message,
    )

    turn = await handle_conversation_turn(
        db,
        conv,
        body.message,
        history,
        paper_text=paper_text,
        paper_title=paper_title,
    )

    handoff_notice_id: int | None = None
    if turn.handoff_notice:
        handoff_msg = ConversationMessage(
            conversation_id=conv_id,
            role="assistant",
            content=turn.handoff_notice,
            agent_name=turn.handoff_notice_agent,
            meta={"type": "handoff"},
        )
        db.add(handoff_msg)
        await db.flush()
        handoff_notice_id = handoff_msg.id

    assistant_msg = ConversationMessage(
        conversation_id=conv_id,
        role="assistant",
        content=turn.reply,
        agent_name=turn.reply_agent,
        meta=turn.meta,
    )
    db.add(assistant_msg)

    conv.active_agent = turn.active_agent
    conv.handoff_meta = turn.handoff_meta

    if len(history) == 0:
        conv.title = body.message[:40] + ("…" if len(body.message) > 40 else "")

    await db.commit()
    await db.refresh(assistant_msg)

    return ChatResponse(
        reply=turn.reply,
        agent_name=turn.reply_agent,
        conversation_id=conv_id,
        message_id=assistant_msg.id,
        meta=turn.meta,
        handoff_notice=turn.handoff_notice,
        handoff_notice_id=handoff_notice_id,
        active_agent=turn.active_agent,
    )
