"""五大业务智能体节点 — 每个节点调用大模型并记录推理轨迹。"""

import json

from langchain_core.messages import HumanMessage, SystemMessage

from app.agents.state import ResearchState
from app.core.llm import get_chat_llm

COORDINATOR_PROMPT = """你是科研文献智能系统的协调智能体（Coordinator Agent）。
根据用户目标从以下模块中选择并规划执行顺序：track（前沿跟踪）、understand（论文理解）、
implement（实现提取）、code（代码生成）、present（讲解/PPT生成）。
输出 JSON：{"plan": ["understand", "implement", ...], "reasoning": "..."}"""


TRACKER_PROMPT = """你是前沿论文跟踪智能体（Tracker Agent）。
对给定的 arXiv 论文列表进行：去重判断、主题归类、相关性排序，并为每篇生成结构化简报：
题目、核心问题、方法、贡献（各 1-2 句）。输出 Markdown 格式的日报/周报。"""


ANALYST_PROMPT = """你是论文辅助理解智能体（Analyst Agent）。
基于论文全文进行科研导向的深度理解，而非简单摘要。需回答：研究问题、方法思路、
核心创新、实验设计优劣、与已有工作的关系。使用中文，结构清晰。"""


EXTRACTOR_PROMPT = """你是论文实现内容提取智能体（Implementation Extractor Agent）。
从论文中抽取复现所需要点：模型结构、输入输出、损失函数、训练细节、超参数、
数据处理流程、实验设置、关键公式。输出 Markdown，含「实现要点清单」和「复现步骤摘要」。"""


CODER_PROMPT = """你是论文到代码生成智能体（Code Generator Agent）。
根据实现要点生成可扩展的项目骨架：目录结构、核心模块伪代码/示例代码、
依赖说明、复现难点提示。不追求完整可运行，但需体现论文方法结构。输出 Markdown+代码块。"""


PRESENTER_PROMPT = """你是论文讲解内容生成智能体（Presenter Agent）。
根据论文理解与实现要点，生成汇报材料。输出 JSON 字符串（不要 markdown 代码围栏）：
{
  "outline": "汇报大纲 markdown",
  "slides": [{"title": "", "bullets": []}],
  "speech_script": "演讲稿",
  "video_script": "视频讲解脚本",
  "style": "academic 或 popular"
}"""


async def coordinator_node(state: ResearchState) -> dict:
    llm = get_chat_llm()
    goals = state.get("goals") or ["understand", "implement", "code", "present"]
    resp = await llm.ainvoke(
        [
            SystemMessage(content=COORDINATOR_PROMPT),
            HumanMessage(content=f"用户目标模块: {goals}\n请输出执行计划 JSON。"),
        ]
    )
    content = resp.content
    try:
        if "```" in content:
            content = content.split("```")[1].replace("json", "").strip()
        plan_data = json.loads(content)
        plan = plan_data.get("plan", goals)
        reasoning = plan_data.get("reasoning", "")
    except (json.JSONDecodeError, AttributeError):
        plan = goals
        reasoning = content
    traces = list(state.get("traces") or [])
    traces.append(
        {
            "agent": "CoordinatorAgent",
            "action": "plan_workflow",
            "thought": reasoning,
            "output": f"执行计划: {plan}",
        }
    )
    return {"goals": plan, "messages": [resp], "traces": traces}


async def tracker_node(state: ResearchState) -> dict:
    llm = get_chat_llm()
    papers = state.get("arxiv_papers") or []
    resp = await llm.ainvoke(
        [
            SystemMessage(content=TRACKER_PROMPT),
            HumanMessage(
                content=f"论文列表（JSON）:\n{json.dumps(papers, ensure_ascii=False)[:12000]}"
            ),
        ]
    )
    traces = list(state.get("traces") or [])
    traces.append(
        {
            "agent": "TrackerAgent",
            "action": "digest_papers",
            "output": (resp.content or "")[:500],
        }
    )
    return {"digest_content": resp.content, "messages": [resp], "traces": traces}


async def analyst_node(state: ResearchState) -> dict:
    llm = get_chat_llm()
    text = (state.get("paper_text") or "")[:28000]
    query = state.get("user_query") or "请全面分析这篇论文"
    resp = await llm.ainvoke(
        [
            SystemMessage(content=ANALYST_PROMPT),
            HumanMessage(content=f"用户问题: {query}\n\n论文内容:\n{text}"),
        ]
    )
    traces = list(state.get("traces") or [])
    traces.append(
        {
            "agent": "AnalystAgent",
            "action": "deep_understanding",
            "thought": query,
            "output": (resp.content or "")[:500],
        }
    )
    return {"understanding": resp.content, "messages": [resp], "traces": traces}


async def extractor_node(state: ResearchState) -> dict:
    llm = get_chat_llm()
    text = (state.get("paper_text") or "")[:28000]
    context = state.get("understanding") or ""
    resp = await llm.ainvoke(
        [
            SystemMessage(content=EXTRACTOR_PROMPT),
            HumanMessage(
                content=f"论文理解摘要:\n{context[:4000]}\n\n论文全文:\n{text}"
            ),
        ]
    )
    traces = list(state.get("traces") or [])
    traces.append(
        {
            "agent": "ImplementationExtractorAgent",
            "action": "extract_implementation",
            "output": (resp.content or "")[:500],
        }
    )
    return {"implementation_notes": resp.content, "messages": [resp], "traces": traces}


async def coder_node(state: ResearchState) -> dict:
    llm = get_chat_llm()
    notes = state.get("implementation_notes") or ""
    resp = await llm.ainvoke(
        [
            SystemMessage(content=CODER_PROMPT),
            HumanMessage(content=f"实现要点:\n{notes[:12000]}"),
        ]
    )
    traces = list(state.get("traces") or [])
    traces.append(
        {
            "agent": "CodeGeneratorAgent",
            "action": "generate_skeleton",
            "output": (resp.content or "")[:500],
        }
    )
    return {"code_skeleton": resp.content, "messages": [resp], "traces": traces}


async def presenter_node(state: ResearchState) -> dict:
    llm = get_chat_llm(temperature=0.3)
    understanding = state.get("understanding") or ""
    impl = state.get("implementation_notes") or ""
    resp = await llm.ainvoke(
        [
            SystemMessage(content=PRESENTER_PROMPT),
            HumanMessage(
                content=f"论文理解:\n{understanding[:6000]}\n\n实现要点:\n{impl[:6000]}"
            ),
        ]
    )
    content = resp.content or "{}"
    try:
        if "```" in content:
            content = content.split("```")[1].replace("json", "").strip()
        presentation = json.loads(content)
    except json.JSONDecodeError:
        presentation = {"outline": content, "slides": [], "speech_script": "", "video_script": ""}
    traces = list(state.get("traces") or [])
    traces.append(
        {
            "agent": "PresenterAgent",
            "action": "generate_presentation",
            "output": str(presentation)[:500],
        }
    )
    return {"presentation": presentation, "messages": [resp], "traces": traces}
