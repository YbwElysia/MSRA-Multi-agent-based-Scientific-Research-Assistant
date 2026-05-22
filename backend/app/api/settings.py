from fastapi import APIRouter
from pydantic import BaseModel

from app.core.config import get_settings, normalize_llm_base_url, save_llm_config

router = APIRouter()


class LLMSettingsIn(BaseModel):
    api_key: str
    base_url: str = "https://api.openai.com/v1"
    model: str = "gpt-4o-mini"


class LLMSettingsOut(BaseModel):
    api_key_set: bool
    base_url: str
    model: str
    embedding_model: str
    hints: dict | None = None


@router.get("/llm", response_model=LLMSettingsOut)
async def get_llm_settings():
    s = get_settings()
    return LLMSettingsOut(
        api_key_set=bool(s.llm_api_key),
        base_url=s.llm_base_url,
        model=s.llm_model,
        embedding_model=s.embedding_model,
        hints={
            "deepseek_base_url": "https://api.deepseek.com",
            "deepseek_models": ["deepseek-v4-flash", "deepseek-v4-pro"],
            "docs": "https://api-docs.deepseek.com/zh-cn/",
        },
    )


@router.post("/llm")
async def update_llm_settings(body: LLMSettingsIn):
    s = get_settings()
    key = body.api_key if body.api_key and body.api_key != "KEEP" else s.llm_api_key
    if not key:
        return {"ok": False, "message": "请提供 API Key"}
    save_llm_config(key, normalize_llm_base_url(body.base_url), body.model)
    return {"ok": True, "message": "配置已保存"}
