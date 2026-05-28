from datetime import datetime
from typing import Any

from pydantic import BaseModel, Field, model_validator


class SubscriptionTrackingConfig(BaseModel):
    daily_fetch_limit: int = Field(default=20, ge=1, le=100)
    daily_brief_limit: int = Field(default=5, ge=0, le=100)
    weekly_fetch_limit: int = Field(default=40, ge=1, le=200)
    weekly_brief_limit: int = Field(default=12, ge=0, le=200)

    @model_validator(mode="after")
    def brief_limits_must_fit_fetch_limits(self):
        if self.daily_brief_limit > self.daily_fetch_limit:
            raise ValueError("日报简报数量不能超过日报采集数量")
        if self.weekly_brief_limit > self.weekly_fetch_limit:
            raise ValueError("周报简报数量不能超过周报采集数量")
        return self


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


class PaperCategoryUpdate(BaseModel):
    category: str = Field(default="未分类", max_length=64)


class SubscriptionCreate(SubscriptionTrackingConfig):
    name: str
    keywords: str = Field(..., description="逗号分隔关键词")
    arxiv_category: str | None = None


class SubscriptionUpdate(SubscriptionTrackingConfig):
    name: str
    keywords: str = Field(..., description="逗号分隔关键词")
    arxiv_category: str | None = None
    is_active: bool = True


class SubscriptionOut(BaseModel):
    id: int
    name: str
    keywords: str
    arxiv_category: str | None
    is_active: bool
    daily_fetch_limit: int = 20
    daily_brief_limit: int = 5
    weekly_fetch_limit: int = 40
    weekly_brief_limit: int = 12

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
