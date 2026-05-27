"""
ReaderAgent — 论文理解专家
ybw [2026-05-23]: 新建此文件，合并原 AnalystAgent + ImplementationExtractorAgent + RAGAgent。

原有三个 Agent 的问题：
  - AnalystAgent 和 RAGAgent 在"理解论文"这件事上功能重叠
  - ImplementationExtractorAgent 依赖 AnalystAgent 的输出，应自然串联
  - RAGAgent 分散在 pipeline.py，实际是 AnalystAgent 的子集

新设计：ReaderAgent 提供三个独立能力，可单独调用：
  1. understand(paper_text, query)         深度理解 + 问答
  2. extract_implementation(paper_text)    抽取复现要点
  3. rag_query(paper_text, query)          基于论文内容的 RAG 问答（简化版，不依赖向量库）
"""

from langchain_core.messages import HumanMessage, SystemMessage

from app.core.llm import get_chat_llm

# ybw [2026-05-23]: 深度理解提示词（合并原 ANALYST_PROMPT）
_UNDERSTAND_PROMPT = """你是科研文献深度理解专家（ReaderAgent · 理解模式）。
基于论文内容进行科研导向的深度分析，需涵盖：
1. 核心研究问题与动机
2. 方法思路与技术路线
3. 核心创新点（相比已有工作的贡献）
4. 实验设计与关键结果
5. 局限性与未来方向

使用中文，结构清晰，每节用 ## 二级标题，专业且有洞察力。"""

# ybw [2026-05-23]: 实现要点提取提示词（原 EXTRACTOR_PROMPT）
_EXTRACT_PROMPT = """你是论文复现要点提取专家（ReaderAgent · 提取模式）。
从论文中系统性地提取复现所需的全部技术细节：
- 模型架构与关键组件
- 输入输出规格
- 损失函数与目标
- 训练流程与超参数
- 数据处理流程
- 实验设置与评测指标
- 关键公式（LaTeX 格式）

输出 Markdown，含「实现要点清单」（checkboxes）和「复现难点提示」两个模块。"""

# ybw [2026-05-23]: RAG 问答提示词（简化版，基于上下文直接回答，不依赖向量库）
_RAG_PROMPT = """你是基于论文内容的问答专家（ReaderAgent · 问答模式）。
请严格基于提供的论文内容回答用户问题，不要凭空编造。
若论文中没有明确信息，请说明"论文中未提及"并给出你的推测（标注为推测）。
回答要准确、简洁、有学术价值。"""


async def understand(paper_text: str, query: str = "请全面深度分析这篇论文", tool_context: str = "") -> str:
    """
    ybw [2026-05-23]: 深度理解论文，替代原 AnalystAgent。
    返回结构化 Markdown 分析报告。
    """
    llm = get_chat_llm()
    truncated = paper_text[:28000]
    evidence = f"\n\nTool observations:\n{tool_context}" if tool_context else ""
    resp = await llm.ainvoke([
        SystemMessage(content=_UNDERSTAND_PROMPT),
        HumanMessage(content=f"用户问题：{query}\n\n论文内容：\n{truncated}{evidence}"),
    ])
    return resp.content or ""


async def extract_implementation(paper_text: str, understanding: str = "", tool_context: str = "") -> str:
    """
    ybw [2026-05-23]: 提取论文实现要点，替代原 ImplementationExtractorAgent。
    understanding 为可选的前置理解摘要（由 understand() 生成）。
    """
    llm = get_chat_llm()
    truncated = paper_text[:28000]
    context = f"论文理解摘要：\n{understanding[:4000]}\n\n" if understanding else ""
    evidence = f"\n\nTool observations:\n{tool_context}" if tool_context else ""
    resp = await llm.ainvoke([
        SystemMessage(content=_EXTRACT_PROMPT),
        HumanMessage(content=f"{context}论文全文：\n{truncated}{evidence}"),
    ])
    return resp.content or ""


async def rag_query(paper_text: str, query: str) -> str:
    """
    ybw [2026-05-23]: 基于论文内容回答特定问题，替代原 RAGAgent（无向量库依赖）。
    适合"这篇论文里 X 是怎么做的？"此类定向问答。
    """
    llm = get_chat_llm()
    # 对超长论文截断，取前 24000 字符（约 6000 token）
    truncated = paper_text[:24000]
    resp = await llm.ainvoke([
        SystemMessage(content=_RAG_PROMPT),
        HumanMessage(content=f"问题：{query}\n\n论文内容：\n{truncated}"),
    ])
    return resp.content or ""


async def run_full_pipeline(paper_text: str, query: str = "") -> dict:
    """
    ybw [2026-05-23]: 串行执行 understand → extract_implementation，返回完整分析结果。
    等同于原 pipeline 中 analyst_node → extractor_node 的串行组合。
    """
    understanding = await understand(paper_text, query or "请全面深度分析这篇论文")
    impl_notes = await extract_implementation(paper_text, understanding)
    return {
        "understanding": understanding,
        "implementation_notes": impl_notes,
    }
