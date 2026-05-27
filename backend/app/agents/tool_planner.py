"""LLM planner + Python executor for ReAct-style paper tools."""

from __future__ import annotations

import json
from typing import Any

from langchain_core.messages import HumanMessage, SystemMessage

from app.agents.paper_tools import TOOL_REGISTRY
from app.core.llm import get_chat_llm

PLANNER_PROMPT = """You are a tool planner for a research-paper assistant.
Choose useful tools before the final agent answer.

Available tools:
- section_locator: find relevant paper sections. args: {"keywords": ["method", "experiment"], "limit": 5}
- formula_extractor: extract formulas and nearby context. args: {"limit": 12}
- figure_table_extractor: extract figure/table captions. args: {"limit": 12}
- method_module_extractor: extract implementation modules from notes. args: {"limit": 10}
- dependency_infer: infer likely Python dependencies. args: {}

Return strict JSON only:
{
  "thought": "short reason",
  "actions": [
    {"tool": "section_locator", "args": {"keywords": ["method", "model"], "limit": 5}}
  ]
}
Use at most 4 actions. Do not invent tools."""


DEFAULT_ACTIONS = {
    "understand": [
        {"tool": "section_locator", "args": {"keywords": ["abstract", "introduction", "method", "experiment"], "limit": 5}},
        {"tool": "formula_extractor", "args": {"limit": 8}},
        {"tool": "figure_table_extractor", "args": {"limit": 8}},
    ],
    "implement": [
        {"tool": "section_locator", "args": {"keywords": ["method", "model", "training", "experiment"], "limit": 6}},
        {"tool": "formula_extractor", "args": {"limit": 12}},
        {"tool": "figure_table_extractor", "args": {"limit": 8}},
    ],
    "code": [
        {"tool": "method_module_extractor", "args": {"limit": 10}},
        {"tool": "dependency_infer", "args": {}},
    ],
}


def _safe_json(text: str) -> dict[str, Any] | None:
    text = (text or "").strip()
    if text.startswith("```"):
        lines = text.splitlines()
        text = "\n".join(lines[1:-1] if lines[-1].strip() == "```" else lines[1:])
    try:
        data = json.loads(text)
        return data if isinstance(data, dict) else None
    except json.JSONDecodeError:
        return None


async def plan_tool_actions(goal: str, user_query: str, context_preview: str) -> dict[str, Any]:
    llm = get_chat_llm(temperature=0.1)
    try:
        resp = await llm.ainvoke([
            SystemMessage(content=PLANNER_PROMPT),
            HumanMessage(content=(
                f"Goal: {goal}\n"
                f"User query: {user_query}\n"
                f"Context preview:\n{context_preview[:3500]}"
            )),
        ])
        plan = _safe_json(resp.content or "")
        if plan and isinstance(plan.get("actions"), list):
            plan["actions"] = plan["actions"][:4]
            return plan
    except Exception:
        pass

    return {
        "thought": "Fallback deterministic tool plan.",
        "actions": DEFAULT_ACTIONS.get(goal, []),
    }


def execute_tool_actions(actions: list[dict[str, Any]], paper_text: str = "", implementation_notes: str = "") -> list[dict[str, Any]]:
    observations: list[dict[str, Any]] = []
    for action in actions[:4]:
        name = action.get("tool")
        args = action.get("args") or {}
        tool = TOOL_REGISTRY.get(name)
        if not tool:
            observations.append({"tool": name, "error": "unknown tool"})
            continue

        try:
            if name in {"method_module_extractor", "dependency_infer"}:
                text = implementation_notes or paper_text
                result = tool(text, **args)
            else:
                result = tool(paper_text, **args)
        except Exception as exc:
            result = {"tool": name, "error": str(exc)}
        observations.append(result)
    return observations


def observations_to_markdown(observations: list[dict[str, Any]]) -> str:
    if not observations:
        return ""
    chunks = ["## Tool Observations"]
    for obs in observations:
        chunks.append(f"### {obs.get('tool', 'tool')}")
        chunks.append("```json")
        chunks.append(json.dumps(obs, ensure_ascii=False, indent=2)[:5000])
        chunks.append("```")
    return "\n".join(chunks)

