"""LangGraph 多智能体编排 — 感知→分析→生成 闭环。"""

from langgraph.graph import END, StateGraph

from app.agents.nodes import (
    analyst_node,
    coder_node,
    coordinator_node,
    extractor_node,
    presenter_node,
    tracker_node,
)
from app.agents.state import ResearchState


def _route_after_coordinator(state: ResearchState) -> str:
    goals = state.get("goals") or []
    if "track" in goals and state.get("arxiv_papers"):
        return "tracker"
    if "understand" in goals:
        return "analyst"
    if "implement" in goals:
        return "extractor"
    if "code" in goals:
        return "coder"
    if "present" in goals:
        return "presenter"
    return "analyst"


def _next_after_analyst(state: ResearchState) -> str:
    goals = state.get("goals") or []
    if "implement" in goals:
        return "extractor"
    if "code" in goals:
        return "coder"
    if "present" in goals:
        return "presenter"
    return END


def _next_after_extractor(state: ResearchState) -> str:
    goals = state.get("goals") or []
    if "code" in goals:
        return "coder"
    if "present" in goals:
        return "presenter"
    return END


def _next_after_coder(state: ResearchState) -> str:
    goals = state.get("goals") or []
    if "present" in goals:
        return "presenter"
    return END


def build_research_graph():
    g = StateGraph(ResearchState)
    g.add_node("coordinator", coordinator_node)
    g.add_node("tracker", tracker_node)
    g.add_node("analyst", analyst_node)
    g.add_node("extractor", extractor_node)
    g.add_node("coder", coder_node)
    g.add_node("presenter", presenter_node)

    g.set_entry_point("coordinator")
    g.add_conditional_edges("coordinator", _route_after_coordinator, {
        "tracker": "tracker",
        "analyst": "analyst",
        "extractor": "extractor",
        "coder": "coder",
        "presenter": "presenter",
    })
    g.add_edge("tracker", "analyst")
    g.add_conditional_edges("analyst", _next_after_analyst, {
        "extractor": "extractor",
        "coder": "coder",
        "presenter": "presenter",
        END: END,
    })
    g.add_conditional_edges("extractor", _next_after_extractor, {
        "coder": "coder",
        "presenter": "presenter",
        END: END,
    })
    g.add_conditional_edges("coder", _next_after_coder, {
        "presenter": "presenter",
        END: END,
    })
    g.add_edge("presenter", END)
    return g.compile()


research_graph = build_research_graph()


async def run_pipeline(state: ResearchState) -> ResearchState:
    return await research_graph.ainvoke(state)
