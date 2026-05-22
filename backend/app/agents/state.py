"""LangGraph 工作流共享状态。"""

from typing import Annotated, TypedDict

from langgraph.graph.message import add_messages


class ResearchState(TypedDict, total=False):
    messages: Annotated[list, add_messages]
    paper_id: int
    paper_title: str
    paper_text: str
    user_query: str
    goals: list[str]
    # 各智能体产出
    understanding: str
    implementation_notes: str
    code_skeleton: str
    presentation: dict
    digest_content: str
    arxiv_papers: list[dict]
    subscription_id: int | None
    task_id: int
    traces: list[dict]
