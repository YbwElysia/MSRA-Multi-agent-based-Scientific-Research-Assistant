"""轻量本地 RAG（JSON 索引）— 用于 exe 打包，不依赖 Chroma/Qdrant。"""

import json
import hashlib
import math
from pathlib import Path
from typing import Any

try:
    from langchain_text_splitters import RecursiveCharacterTextSplitter
except ImportError:
    from langchain.text_splitter import RecursiveCharacterTextSplitter

from app.core.config import get_settings
from app.core.paths import get_data_dir


def _cosine(a: list[float], b: list[float]) -> float:
    dot = sum(x * y for x, y in zip(a, b))
    na = math.sqrt(sum(x * x for x in a)) or 1e-9
    nb = math.sqrt(sum(x * x for x in b)) or 1e-9
    return dot / (na * nb)


def _text_hash(text: str) -> str:
    return hashlib.sha256((text or "").encode("utf-8")).hexdigest()


class LocalPaperRAG:
    def __init__(self):
        self.index_dir = get_data_dir() / "rag_index"
        self.index_dir.mkdir(parents=True, exist_ok=True)
        self._embeddings = None

    def _get_embeddings(self):
        if self._embeddings is None:
            from app.core.llm import get_embeddings

            self._embeddings = get_embeddings()
        return self._embeddings

    def _path(self, paper_id: int) -> Path:
        return self.index_dir / f"paper_{paper_id}.json"

    def has_current_index(self, paper_id: int, text: str) -> bool:
        p = self._path(paper_id)
        if not p.exists():
            return False
        try:
            data = json.loads(p.read_text(encoding="utf-8"))
        except Exception:
            return False
        chunks = data.get("chunks") or []
        if not chunks:
            return False
        return data.get("text_hash") == _text_hash(text)

    def index_paper(self, paper_id: int, text: str) -> int:
        splitter = RecursiveCharacterTextSplitter(chunk_size=800, chunk_overlap=120)
        chunks = splitter.split_text(text)
        if not chunks:
            return 0
        vectors: list[list[float]] = []
        try:
            vectors = self._get_embeddings().embed_documents(chunks)
        except Exception:
            vectors = []
        payload = {"chunks": chunks, "vectors": vectors, "text_hash": _text_hash(text)}
        self._path(paper_id).write_text(json.dumps(payload, ensure_ascii=False), encoding="utf-8")
        return len(chunks)

    def search(self, paper_id: int, query: str, top_k: int = 6) -> list[dict[str, Any]]:
        p = self._path(paper_id)
        if not p.exists():
            return []
        data = json.loads(p.read_text(encoding="utf-8"))
        chunks: list[str] = data.get("chunks") or []
        vectors: list[list[float]] = data.get("vectors") or []

        if vectors and len(vectors) == len(chunks):
            try:
                qv = self._get_embeddings().embed_query(query)
                scored = [(i, _cosine(qv, v)) for i, v in enumerate(vectors)]
                scored.sort(key=lambda x: x[1], reverse=True)
                return [
                    {"text": chunks[i], "score": s}
                    for i, s in scored[:top_k]
                    if chunks[i]
                ]
            except Exception:
                pass

        # 关键词回退
        words = [w for w in query.lower().split() if len(w) > 1]
        ranked = []
        for i, c in enumerate(chunks):
            cl = c.lower()
            score = sum(cl.count(w) for w in words) if words else 1
            ranked.append((i, score))
        ranked.sort(key=lambda x: x[1], reverse=True)
        return [{"text": chunks[i], "score": float(s)} for i, s in ranked[:top_k] if s > 0] or [
            {"text": chunks[i], "score": 0.0} for i in range(min(top_k, len(chunks)))
        ]

    async def answer_with_rag(
        self,
        paper_id: int,
        question: str,
        paper_title: str,
        history: list[dict[str, str]] | None = None,
    ) -> tuple[str, list[dict]]:
        from langchain_core.messages import HumanMessage, SystemMessage

        from app.core.llm import get_chat_llm

        hits = self.search(paper_id, question)
        context = "\n\n---\n\n".join(h["text"] for h in hits if h.get("text"))
        history_text = ""
        if history:
            turns = []
            for i, item in enumerate(history, start=1):
                q = (item.get("question") or "").strip()
                a = (item.get("answer") or "").strip()
                if q or a:
                    turns.append(f"第 {i} 轮\n用户：{q}\n助手：{a[:1200]}")
            if turns:
                history_text = "历史问答上下文：\n" + "\n\n".join(turns) + "\n\n"
        llm = get_chat_llm()
        resp = await llm.ainvoke(
            [
                SystemMessage(
                    content=(
                        "你是论文 RAG 问答智能体。仅基于提供的论文片段回答，"
                        "若信息不足请说明。用中文。"
                    )
                ),
                HumanMessage(
                    content=f"论文: {paper_title}\n{history_text}当前问题: {question}\n\n相关片段:\n{context}"
                ),
            ]
        )
        return resp.content or "", hits
