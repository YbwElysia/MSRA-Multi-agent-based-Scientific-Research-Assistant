from datetime import datetime
from typing import Any

from pydantic import BaseModel, Field


class AgentTraceOut(BaseModel):
    id: int
    agent_name: str
    step: int
    action: str
    thought: str | None
    tool_calls: dict | None
    output_summary: str | None
    created_at: datetime

    model_config = {"from_attributes": True}


class AgentTaskOut(BaseModel):
    id: int
    task_type: str
    status: str
    paper_id: int | None
    input_payload: dict | None
    result: dict | None
    error_message: str | None
    created_at: datetime
    traces: list[AgentTraceOut] = []

    model_config = {"from_attributes": True}


class PaperOut(BaseModel):
    id: int
    title: str
    authors: str | None
    abstract: str | None
    arxiv_id: str | None
    source: str
    category: str = "未分类"
    parse_status: str
    created_at: datetime

    model_config = {"from_attributes": True}


class PaperDetail(PaperOut):
    parsed_markdown: str | None = None
    user_notes: str | None = None


class PaperCategoryUpdate(BaseModel):
    category: str = Field(default="未分类", max_length=64)


class PaperNotesUpdate(BaseModel):
    user_notes: str = ""


class SubscriptionCreate(BaseModel):
    name: str
    keywords: str = Field(..., description="逗号分隔关键词")
    arxiv_category: str | None = None


class SubscriptionOut(BaseModel):
    id: int
    name: str
    keywords: str
    arxiv_category: str | None
    is_active: bool

    model_config = {"from_attributes": True}


class QARequest(BaseModel):
    paper_id: int
    question: str
    compare_paper_ids: list[int] = []


class PipelineRequest(BaseModel):
    paper_id: int
    goals: list[str] = Field(
        default=["understand", "implement", "code", "present"],
        description="understand|implement|code|present",
    )


class ArxivFetchRequest(BaseModel):
    query: str
    max_results: int = 10


class DigestOut(BaseModel):
    id: int
    digest_type: str
    title: str
    content_markdown: str
    meta: dict | None = None
    subscription_id: int | None = None
    created_at: datetime

    model_config = {"from_attributes": True}


class ArtifactOut(BaseModel):
    id: int
    paper_id: int
    artifact_type: str
    title: str
    content: str
    file_path: str | None
    meta: dict | None
    created_at: datetime

    model_config = {"from_attributes": True}


class MessageResponse(BaseModel):
    message: str
    task_id: int | None = None
    data: Any = None
