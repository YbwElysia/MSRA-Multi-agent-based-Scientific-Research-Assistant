"""OpenAI 兼容大模型与 Embedding 客户端。"""

from functools import lru_cache

from langchain_openai import ChatOpenAI, OpenAIEmbeddings
from openai import AsyncOpenAI

from app.core.config import get_settings


@lru_cache
def get_chat_llm(temperature: float = 0.2, streaming: bool = False) -> ChatOpenAI:
    # ybw [2026-05-23]: 新增 streaming 参数，供 MainAgent 流式输出使用
    s = get_settings()
    return ChatOpenAI(
        model=s.llm_model,
        api_key=s.llm_api_key or "not-set",
        base_url=s.llm_base_url,
        temperature=temperature,
        streaming=streaming,
        request_timeout=120,
        max_retries=2,
    )


@lru_cache
def get_embeddings() -> OpenAIEmbeddings:
    s = get_settings()
    return OpenAIEmbeddings(
        model=s.embedding_model,
        api_key=s.llm_api_key or "not-set",
        base_url=s.llm_base_url,
    )


def get_async_openai() -> AsyncOpenAI:
    s = get_settings()
    return AsyncOpenAI(api_key=s.llm_api_key, base_url=s.llm_base_url)
