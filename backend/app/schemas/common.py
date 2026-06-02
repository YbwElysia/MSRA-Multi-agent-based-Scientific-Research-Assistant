from datetime import date, datetime
from typing import Any

from pydantic import BaseModel, Field, field_validator, model_validator


class SubscriptionTrackingConfig(BaseModel):
    daily_fetch_limit: int = Field(default=5, ge=1, le=100)
    daily_brief_limit: int = Field(default=2, ge=0, le=100)
    weekly_fetch_limit: int = Field(default=15, ge=1, le=200)
    weekly_brief_limit: int = Field(default=4, ge=0, le=200)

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
    user_notes: str | None = None


class PaperCategoryUpdate(BaseModel):
    category: str = Field(default="未分类", max_length=64)


class PaperTitleUpdate(BaseModel):
    title: str = Field(..., min_length=1, max_length=512)


class PaperNotesUpdate(BaseModel):
    user_notes: str = ""


class SubscriptionPayload(SubscriptionTrackingConfig):
    name: str
    user_query: str | None = Field(default=None, description="用户输入的研究方向或关键词")
    keywords: str | None = Field(default=None, description="兼容旧字段，等同于 user_query")
    arxiv_category: str = Field(..., description="arXiv 大领域 archive")

    @field_validator("name", "arxiv_category")
    @classmethod
    def required_text(cls, value: str):
        if not value or not value.strip():
            raise ValueError("必填字段不能为空")
        return value.strip()

    @model_validator(mode="after")
    def user_query_required(self):
        query = (self.user_query or self.keywords or "").strip()
        if not query:
            raise ValueError("研究方向不能为空")
        self.user_query = query
        self.keywords = query
        return self


class SubscriptionCreate(SubscriptionPayload):
    pass


class SubscriptionUpdate(SubscriptionPayload):
    is_active: bool = True


class SubscriptionOut(BaseModel):
    id: int
    name: str
    keywords: str
    user_query: str | None = None
    search_query: str | None = None
    query_strategy: dict | None = None
    arxiv_category: str | None
    arxiv_category_label: str | None = None
    is_active: bool
    deleted_at: datetime | None = None
    daily_fetch_limit: int = 5
    daily_brief_limit: int = 2
    weekly_fetch_limit: int = 15
    weekly_brief_limit: int = 4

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
    run_date: date | None = None
    period_key: str | None = None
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
