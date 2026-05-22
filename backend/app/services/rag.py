"""向量检索 — 桌面版使用本地 JSON 索引（rag_local）。"""

from app.services.rag_local import LocalPaperRAG


def get_paper_rag() -> LocalPaperRAG:
    return LocalPaperRAG()
