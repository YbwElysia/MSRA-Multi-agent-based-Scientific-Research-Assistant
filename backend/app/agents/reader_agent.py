"""
ReaderAgent — 论文理解专家
ybw [2026-05-23]: 新建此文件，合并原 AnalystAgent + ImplementationExtractorAgent。

原有 Agent 的问题：
  - ImplementationExtractorAgent 依赖 AnalystAgent 的输出，应自然串联

新设计：ReaderAgent 提供两个独立能力，可单独调用：
  1. understand(paper_text, query)         深度理解 + 问答
  2. extract_implementation(paper_text)    抽取复现要点
"""

from langchain_core.messages import HumanMessage, SystemMessage

from app.core.llm import get_chat_llm

_DIRECT_TEXT_LIMIT = 28000
_CHUNK_SIZE = 12000
_CHUNK_OVERLAP = 800
_COMBINED_NOTES_LIMIT = 30000
_MAX_CHUNKS_PER_PASS = 5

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


def _split_text(text: str, chunk_size: int = _CHUNK_SIZE, overlap: int = _CHUNK_OVERLAP) -> list[str]:
    """按字符窗口切分长论文，保留少量重叠避免段落边界信息丢失。"""
    text = text or ""
    if len(text) <= chunk_size:
        return [text] if text else []

    chunks: list[str] = []
    start = 0
    while start < len(text):
        end = min(start + chunk_size, len(text))
        chunks.append(text[start:end])
        if end >= len(text):
            break
        start = max(end - overlap, 0)
    return chunks


def _select_representative_chunks(chunks: list[str], limit: int = _MAX_CHUNKS_PER_PASS) -> list[tuple[int, int, str]]:
    total = len(chunks)
    if total <= limit:
        return [(i + 1, total, chunk) for i, chunk in enumerate(chunks)]

    if limit <= 1:
        indexes = [0]
    else:
        indexes = sorted({round(i * (total - 1) / (limit - 1)) for i in range(limit)})
    return [(idx + 1, total, chunks[idx]) for idx in indexes]


async def _read_chunks(paper_text: str, task: str) -> str:
    """
    对长论文逐块阅读，生成中间笔记；最终理解/提取再基于这些笔记汇总。
    这不是 RAG 检索，而是 map-reduce 式全文覆盖。
    """
    llm = get_chat_llm()
    chunks = _select_representative_chunks(_split_text(paper_text))
    notes: list[str] = []

    for i, total, chunk in chunks:
        resp = await llm.ainvoke([
            SystemMessage(content="你是论文分块阅读助手。请只基于当前片段提取信息，不要补充片段外内容。"),
            HumanMessage(content=(
                f"任务：{task}\n"
                f"当前是第 {i}/{total} 个论文代表性片段。\n\n"
                "请提取本片段中与任务相关的信息，保留章节、方法、公式、实验、数据集、结论等关键细节。\n\n"
                f"论文片段：\n{chunk}"
            )),
        ])
        notes.append(f"## 片段 {i}/{total}\n{resp.content or ''}")

    return "\n\n".join(notes)[:_COMBINED_NOTES_LIMIT]


async def understand(paper_text: str, query: str = "请全面深度分析这篇论文") -> str:
    """
    ybw [2026-05-23]: 深度理解论文，替代原 AnalystAgent。
    返回结构化 Markdown 分析报告。
    """
    llm = get_chat_llm()
    if len(paper_text) > _DIRECT_TEXT_LIMIT:
        chunk_notes = await _read_chunks(paper_text, "全文理解")
        resp = await llm.ainvoke([
            SystemMessage(content=_UNDERSTAND_PROMPT),
            HumanMessage(content=(
                f"用户问题：{query}\n\n"
                "下面是按论文顺序生成的分块阅读笔记，请综合所有片段，输出完整的结构化论文理解结果。\n\n"
                f"{chunk_notes}"
            )),
        ])
        return resp.content or ""

    truncated = paper_text[:_DIRECT_TEXT_LIMIT]
    resp = await llm.ainvoke([
        SystemMessage(content=_UNDERSTAND_PROMPT),
        HumanMessage(content=f"用户问题：{query}\n\n论文内容：\n{truncated}"),
    ])
    return resp.content or ""


async def extract_implementation(paper_text: str, understanding: str = "") -> str:
    """
    ybw [2026-05-23]: 提取论文实现要点，替代原 ImplementationExtractorAgent。
    understanding 为可选的前置理解摘要（由 understand() 生成）。
    """
    llm = get_chat_llm()
    context = f"论文理解摘要：\n{understanding[:4000]}\n\n" if understanding else ""
    if len(paper_text) > _DIRECT_TEXT_LIMIT:
        chunk_notes = await _read_chunks(paper_text, "实现要点提取")
        resp = await llm.ainvoke([
            SystemMessage(content=_EXTRACT_PROMPT),
            HumanMessage(content=(
                f"{context}"
                "下面是按论文顺序生成的分块实现要点笔记，请综合所有片段，整理出完整复现信息。\n\n"
                f"{chunk_notes}"
            )),
        ])
        return resp.content or ""

    truncated = paper_text[:_DIRECT_TEXT_LIMIT]
    resp = await llm.ainvoke([
        SystemMessage(content=_EXTRACT_PROMPT),
        HumanMessage(content=f"{context}论文全文：\n{truncated}"),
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
