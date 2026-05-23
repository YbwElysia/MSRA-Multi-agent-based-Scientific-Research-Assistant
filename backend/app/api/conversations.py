"""
对话管理 API — MainAgent 多轮对话入口
ybw [2026-05-23]: 新建此文件。

端点：
  POST   /api/conversations              创建新对话
  GET    /api/conversations              列出所有对话（摘要）
  GET    /api/conversations/{id}         获取对话详情（含消息列表）
  DELETE /api/conversations/{id}         删除对话
  POST   /api/conversations/{id}/chat    发送消息并触发 MainAgent
"""

from datetime import datetime

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.agents import main_agent
from app.core.database import get_db
from app.models.entities import Conversation, ConversationMessage

router = APIRouter()


# ── Pydantic 模型 ─────────────────────────────────────────────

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


# ybw [2026-05-23]: 列表接口用轻量摘要模型，不含 messages，避免触发懒加载
class ConversationSummary(BaseModel):
    id: int
    title: str
    paper_id: int | None
    created_at: datetime
    updated_at: datetime

    class Config:
        from_attributes = True


# 详情接口用完整模型（含 messages，需配合 selectinload）
class ConversationOut(BaseModel):
    id: int
    title: str
    paper_id: int | None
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


# ── 端点实现 ─────────────────────────────────────────────────

@router.post("", response_model=ConversationSummary, status_code=201)
async def create_conversation(
    body: ConversationCreate,
    db: AsyncSession = Depends(get_db),
):
    """
    ybw [2026-05-23]: 创建新对话会话。
    返回 ConversationSummary（不含 messages），避免 SQLAlchemy 异步懒加载崩溃。
    """
    conv = Conversation(title=body.title, paper_id=body.paper_id)
    db.add(conv)
    await db.commit()
    # ybw [2026-05-23]: 用 ConversationSummary 返回，不涉及 messages 关系，
    # 因此不需要 selectinload，也不会触发懒加载。
    await db.refresh(conv)
    return conv


@router.get("", response_model=list[ConversationSummary])
async def list_conversations(db: AsyncSession = Depends(get_db)):
    """
    ybw [2026-05-23]: 列出所有对话摘要（不含消息体）。
    使用 ConversationSummary 避免 N+1 查询和懒加载崩溃。
    """
    result = await db.execute(
        select(Conversation).order_by(Conversation.updated_at.desc())
    )
    return result.scalars().all()


@router.get("/{conv_id}", response_model=ConversationOut)
async def get_conversation(conv_id: int, db: AsyncSession = Depends(get_db)):
    """ybw [2026-05-23]: 获取对话详情，含完整消息列表。"""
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
    """ybw [2026-05-23]: 删除对话及其所有消息。"""
    result = await db.execute(
        select(Conversation).where(Conversation.id == conv_id)
    )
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
    """
    ybw [2026-05-23]: 发送消息并触发 MainAgent 回复。
    流程：
      1. 加载历史消息
      2. 保存用户消息
      3. 调用 MainAgent.chat_sync()
      4. 检测意图，若需要专家则标注 agent_name
      5. 保存 Assistant 消息
      6. 返回回复
    """
    # 加载对话及历史消息
    result = await db.execute(
        select(Conversation)
        .options(selectinload(Conversation.messages))
        .where(Conversation.id == conv_id)
    )
    conv = result.scalar_one_or_none()
    if not conv:
        raise HTTPException(404, "对话不存在")

    # 构建历史列表
    history = [
        {"role": msg.role, "content": msg.content}
        for msg in conv.messages
    ]

    # 保存用户消息
    user_msg = ConversationMessage(
        conversation_id=conv_id,
        role="user",
        content=body.message,
    )
    db.add(user_msg)
    await db.flush()

    # 检测意图（决定 agent_name 标注）
    intent = main_agent.detect_intent(body.message)
    agent_name = "MainAgent"
    if intent:
        agent_map = {
            ("reader", "understand"): "ReaderAgent",
            ("reader", "extract"): "ReaderAgent",
            ("builder", "code"): "BuilderAgent",
            ("builder", "slides"): "BuilderAgent",
            ("librarian", "download"): "LibrarianAgent",
        }
        agent_name = agent_map.get(intent, "MainAgent")

    # 调用 MainAgent（同步版本）
    try:
        reply = await main_agent.chat_sync(
            user_message=body.message,
            history=history,
            paper_text=body.paper_text,
            paper_title=body.paper_title,
        )
    except Exception as e:
        reply = f"⚠️ 服务暂时不可用：{e}\n\n请检查大模型 API 配置（设置页面）。"
        agent_name = "MainAgent"

    # 保存 Assistant 消息
    assistant_msg = ConversationMessage(
        conversation_id=conv_id,
        role="assistant",
        content=reply,
        agent_name=agent_name,
    )
    db.add(assistant_msg)

    # ybw [2026-05-23]: 用 history 的长度判断是否是第一条消息（避免 commit 后访问 conv.messages）
    if len(history) == 0:
        conv.title = body.message[:40] + ("…" if len(body.message) > 40 else "")

    await db.commit()
    await db.refresh(assistant_msg)

    return ChatResponse(
        reply=reply,
        agent_name=agent_name,
        conversation_id=conv_id,
        message_id=assistant_msg.id,
    )
