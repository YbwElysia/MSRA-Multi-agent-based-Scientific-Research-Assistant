"""
LangGraph 智能体节点 — 供 graph.py 调用的异步节点函数。
ybw [2026-05-23]: 重构说明：
  - 删除死代码 tracker_node（从未被实际调用，TrackerAgent 工具链在 tracker_service.py）
  - 删除 coordinator_node（原 CoordinatorAgent 只是复读 goals，无实际意义）
  - 保留 analyst_node / extractor_node / coder_node / presenter_node 作为内部节点
    （底层调用已转发给 ReaderAgent / BuilderAgent，保持向后兼容）
  - 新增 main_node 作为入口（调用 MainAgent）

架构对应关系：
  main_node      → main_agent.chat_sync()
  analyst_node   → reader_agent.understand()
  extractor_node → reader_agent.extract_implementation()
  coder_node     → builder_agent.generate_code()
  presenter_node → builder_agent.generate_slides()
"""

from app.agents import builder_agent, main_agent, reader_agent
from app.agents.state import ResearchState
from app.agents.tool_planner import execute_tool_actions, observations_to_markdown, plan_tool_actions


async def _plan_and_execute_tools(
    goal: str,
    agent_name: str,
    state: ResearchState,
    context_text: str,
) -> tuple[str, list[dict]]:
    plan = await plan_tool_actions(
        goal=goal,
        user_query=state.get("user_query") or goal,
        context_preview=context_text,
    )
    observations = execute_tool_actions(
        plan.get("actions") or [],
        paper_text=state.get("paper_text") or "",
        implementation_notes=state.get("implementation_notes") or "",
    )
    traces = [
        {
            "agent": agent_name,
            "action": "plan_tools",
            "thought": plan.get("thought"),
            "tool_calls": {"actions": plan.get("actions") or []},
            "output": f"Planned {len(plan.get('actions') or [])} tool action(s).",
        }
    ]
    for obs in observations:
        traces.append(
            {
                "agent": agent_name,
                "action": f"call_tool:{obs.get('tool', 'unknown')}",
                "tool_calls": obs,
                "output": str(obs)[:500],
            }
        )
    return observations_to_markdown(observations), traces


# ybw [2026-05-23]: 新增 main_node，替代原 coordinator_node
async def main_node(state: ResearchState) -> dict:
    """MainAgent 入口节点：理解用户意图，决策后续流程。"""
    user_query = state.get("user_query") or "请分析这篇论文"
    paper_text = state.get("paper_text") or ""
    paper_title = state.get("paper_title") or ""

    # 从状态中重建简短历史（任务流程中通常只有一轮）
    history: list[dict] = []

    response = await main_agent.chat_sync(
        user_message=user_query,
        history=history,
        paper_text=paper_text if paper_text else None,
        paper_title=paper_title if paper_title else None,
    )

    # 检测是否需要路由到专家 Agent
    intent = main_agent.detect_intent(user_query)
    goals = state.get("goals") or []
    if intent:
        agent, action = intent
        if agent == "reader" and action == "understand" and "understand" not in goals:
            goals = ["understand"] + goals
        elif agent == "reader" and action == "extract" and "implement" not in goals:
            goals = ["implement"] + goals
        elif agent == "builder" and action == "code" and "code" not in goals:
            goals = ["code"] + goals
        elif agent == "builder" and action == "slides" and "present" not in goals:
            goals = ["present"] + goals

    traces = list(state.get("traces") or [])
    traces.append({
        "agent": "MainAgent",
        "action": "route_and_respond",
        "thought": user_query,
        "output": (response or "")[:500],
    })
    return {"goals": goals, "understanding": response, "traces": traces}


async def analyst_node(state: ResearchState) -> dict:
    """
    ybw [2026-05-23]: 委托给 ReaderAgent.understand()，保持节点名称向后兼容。
    """
    paper_text = state.get("paper_text") or ""
    query = state.get("user_query") or "请全面深度分析这篇论文"

    tool_context, tool_traces = await _plan_and_execute_tools("understand", "ReaderAgent", state, paper_text)
    result = await reader_agent.understand(paper_text, query, tool_context=tool_context)

    traces = list(state.get("traces") or [])
    traces.extend(tool_traces)
    traces.append({
        "agent": "ReaderAgent",
        "action": "understand",
        "thought": query,
        "output": (result or "")[:500],
    })
    return {"understanding": result, "traces": traces}


async def extractor_node(state: ResearchState) -> dict:
    """
    ybw [2026-05-23]: 委托给 ReaderAgent.extract_implementation()，保持节点名称向后兼容。
    """
    paper_text = state.get("paper_text") or ""
    understanding = state.get("understanding") or ""

    tool_context, tool_traces = await _plan_and_execute_tools("implement", "ReaderAgent", state, paper_text)
    result = await reader_agent.extract_implementation(paper_text, understanding, tool_context=tool_context)

    traces = list(state.get("traces") or [])
    traces.extend(tool_traces)
    traces.append({
        "agent": "ReaderAgent",
        "action": "extract_implementation",
        "output": (result or "")[:500],
    })
    return {"implementation_notes": result, "traces": traces}


async def coder_node(state: ResearchState) -> dict:
    """
    ybw [2026-05-23]: 委托给 BuilderAgent.generate_code()，保持节点名称向后兼容。
    """
    impl_notes = state.get("implementation_notes") or ""

    tool_context, tool_traces = await _plan_and_execute_tools("code", "BuilderAgent", state, impl_notes)
    result = await builder_agent.generate_code(impl_notes, tool_context=tool_context)

    traces = list(state.get("traces") or [])
    traces.extend(tool_traces)
    traces.append({
        "agent": "BuilderAgent",
        "action": "generate_code",
        "output": (result or "")[:500],
    })
    return {"code_skeleton": result, "traces": traces}


async def presenter_node(state: ResearchState) -> dict:
    """
    ybw [2026-05-23]: 委托给 BuilderAgent.generate_slides()，保持节点名称向后兼容。
    """
    understanding = state.get("understanding") or ""
    impl_notes = state.get("implementation_notes") or ""

    presentation = await builder_agent.generate_slides(understanding, impl_notes)

    traces = list(state.get("traces") or [])
    traces.append({
        "agent": "BuilderAgent",
        "action": "generate_slides",
        "output": str(presentation)[:500],
    })
    return {"presentation": presentation, "traces": traces}
