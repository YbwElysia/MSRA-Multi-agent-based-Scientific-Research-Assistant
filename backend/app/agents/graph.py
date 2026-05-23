"""
LangGraph 多智能体编排
ybw [2026-05-23]: 重构说明：
  - 移除 tracker 节点（死代码，真实 TrackerAgent 在 tracker_service.py 工具链中）
  - 替换 coordinator → main_node（真正的意图理解 + 路由）
  - 保持 analyst / extractor / coder / presenter 节点（向后兼容 pipeline.py）
  - 简化路由逻辑
"""

from langgraph.graph import END, StateGraph

from app.agents.nodes import (
    analyst_node,
    coder_node,
    extractor_node,
    main_node,
    presenter_node,
)
from app.agents.state import ResearchState


def _route_after_main(state: ResearchState) -> str:
    """ybw [2026-05-23]: main_node 执行后根据 goals 决定下一步。"""
    goals = state.get("goals") or []
    if "understand" in goals:
        return "analyst"
    if "implement" in goals:
        return "extractor"
    if "code" in goals:
        return "coder"
    if "present" in goals:
        return "presenter"
    # 无专家任务，main_node 自身已给出回答
    return END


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
    # ybw [2026-05-23]: 入口改为 main_node，替代原 coordinator
    g.add_node("main", main_node)
    g.add_node("analyst", analyst_node)
    g.add_node("extractor", extractor_node)
    g.add_node("coder", coder_node)
    g.add_node("presenter", presenter_node)

    g.set_entry_point("main")
    g.add_conditional_edges("main", _route_after_main, {
        "analyst": "analyst",
        "extractor": "extractor",
        "coder": "coder",
        "presenter": "presenter",
        END: END,
    })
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
