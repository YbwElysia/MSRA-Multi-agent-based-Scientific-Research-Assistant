"""
BuilderAgent — 内容生成专家
ybw [2026-05-23]: 新建此文件，合并原 CodeGeneratorAgent + PresenterAgent。

原问题：
  - CodeGeneratorAgent 和 PresenterAgent 各自独立调用 LLM，无法复用上下文
  - Presenter 输出的 JSON 解析容易失败

新设计：BuilderAgent 提供两个能力：
  1. generate_code(impl_notes)    生成可扩展项目代码框架
  2. generate_slides(understanding, impl_notes, style)  生成 PPT/汇报材料
"""

import json

from langchain_core.messages import HumanMessage, SystemMessage

from app.core.llm import get_chat_llm

# ybw [2026-05-23]: 代码生成提示词（原 CODER_PROMPT）
_CODE_PROMPT = """你是论文复现代码框架生成专家（BuilderAgent · 代码模式）。
根据提供的实现要点，生成：
1. 项目目录结构（tree 格式）
2. 核心模块伪代码/示例代码（Python 优先）
3. 主要依赖说明（requirements.txt 格式）
4. 复现难点与注意事项
5. 推荐的训练/运行命令

不追求完整可运行，但需体现论文的核心方法结构。输出 Markdown + 代码块。"""

# ybw [2026-05-23]: 汇报材料生成提示词（原 PRESENTER_PROMPT，优化 JSON 稳定性）
_SLIDES_PROMPT = """你是学术汇报材料生成专家（BuilderAgent · 汇报模式）。
根据提供的论文理解与实现要点，生成完整汇报材料。

输出严格符合以下 JSON 格式（不要加任何 markdown 围栏，直接输出 JSON）：
{
  "outline": "汇报大纲（Markdown 格式）",
  "slides": [
    {"title": "幻灯片标题", "bullets": ["要点1", "要点2"]}
  ],
  "speech_script": "完整演讲稿（中文，自然口语风格）",
  "video_script": "视频讲解脚本（带停顿/强调标注）",
  "style": "academic"
}"""


async def generate_code(implementation_notes: str, tool_context: str = "") -> str:
    """
    ybw [2026-05-23]: 根据实现要点生成代码框架，替代原 CodeGeneratorAgent。
    """
    llm = get_chat_llm()
    truncated = implementation_notes[:12000]
    evidence = f"\n\nTool observations:\n{tool_context}" if tool_context else ""
    resp = await llm.ainvoke([
        SystemMessage(content=_CODE_PROMPT),
        HumanMessage(content=f"实现要点：\n{truncated}{evidence}"),
    ])
    return resp.content or ""


async def generate_slides(
    understanding: str,
    implementation_notes: str = "",
    style: str = "academic",
) -> dict:
    """
    ybw [2026-05-23]: 生成 PPT/汇报材料，替代原 PresenterAgent。
    返回结构化字典，解析失败时 fallback 为纯文本 outline。
    """
    llm = get_chat_llm(temperature=0.3)
    u_trunc = understanding[:6000]
    i_trunc = implementation_notes[:6000] if implementation_notes else "（未提供实现要点）"

    resp = await llm.ainvoke([
        SystemMessage(content=_SLIDES_PROMPT),
        HumanMessage(content=(
            f"风格要求：{style}\n\n"
            f"论文理解：\n{u_trunc}\n\n"
            f"实现要点：\n{i_trunc}"
        )),
    ])

    content = (resp.content or "{}").strip()
    # ybw [2026-05-23]: 清理 markdown 代码围栏（模型有时仍会加）
    if content.startswith("```"):
        lines = content.split("\n")
        content = "\n".join(lines[1:-1]) if lines[-1].strip() == "```" else "\n".join(lines[1:])

    try:
        return json.loads(content)
    except json.JSONDecodeError:
        # Fallback：将原始文本作为 outline 返回
        return {
            "outline": content,
            "slides": [],
            "speech_script": "",
            "video_script": "",
            "style": style,
        }
