from fastapi import APIRouter

from app.core.config import get_settings

router = APIRouter()


@router.get("/health")
async def health():
    s = get_settings()
    return {
        "status": "ok",
        "service": "科研文献分析与辅助生成系统",
        "llm_configured": bool(s.llm_api_key),
        "model": s.llm_model,
    }


@router.get("/architecture")
async def architecture():
    """系统架构说明 — 体现分层与智能体设计。"""
    return {
        "layers": [
            "数据接入层 (arXiv / PDF / BibTeX)",
            "文献理解层 (PyMuPDF 解析 + 本地 RAG 索引)",
            "任务执行层 (LangGraph 多智能体编排)",
            "内容生成层 (LLM 云端 API)",
            "用户交互层 (Vue3 Web)",
        ],
        "agents": [
            {"name": "CoordinatorAgent", "role": "协调规划工作流"},
            {
                "name": "TrackerAgent",
                "role": "前沿跟踪；工具: arxiv_daily_fetch, papers_dedupe, library_recommend, papers_rank_cluster, paper_brief_generate, digest_compose",
            },
            {"name": "AnalystAgent", "role": "论文深度理解与问答"},
            {"name": "ImplementationExtractorAgent", "role": "实现要点提取"},
            {"name": "CodeGeneratorAgent", "role": "论文到代码骨架"},
            {"name": "PresenterAgent", "role": "PPT/讲稿/视频脚本生成"},
            {"name": "RAGAgent", "role": "向量检索增强问答"},
        ],
        "workflow": "感知(采集) → 分析(理解/RAG) → 生成(提取/代码/讲解) → 反馈(任务轨迹)",
    }
