import os
from functools import lru_cache
from pathlib import Path

from pydantic_settings import BaseSettings, SettingsConfigDict

from app.core.paths import get_data_dir, get_project_root


def _configured_env_file() -> Path | None:
    raw = os.environ.get("DIANZI_ENV_FILE")
    if not raw:
        return None
    return Path(raw).expanduser()


def _env_files() -> tuple[str, ...]:
    root = get_project_root()
    files = [root / ".env", Path(".env"), Path.cwd() / ".env", _configured_env_file()]
    return tuple(str(p) for p in dict.fromkeys(files) if Path(p).is_file())


def _read_env_value(key: str, env_files: tuple[str, ...]) -> str:
    val = os.environ.get(key)
    if val:
        return val.strip().strip('"').strip("'")

    prefix = f"{key}="
    for env_file in reversed(env_files):
        for line in Path(env_file).read_text(encoding="utf-8").splitlines():
            stripped = line.strip()
            if stripped.startswith(prefix):
                return stripped[len(prefix) :].strip().strip('"').strip("'")
    return ""


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file_encoding="utf-8", extra="ignore")

    app_mode: str = "desktop"
    vector_backend: str = "local"

    llm_api_key: str = ""
    llm_base_url: str = "https://api.openai.com/v1"
    llm_model: str = "gpt-4o-mini"
    embedding_model: str = "text-embedding-3-small"
    database_url: str = ""

    secret_key: str = "dev-secret-change-me"
    upload_dir: Path = Path("./data/uploads")
    export_dir: Path = Path("./data/exports")
    cors_origins: str = "http://localhost:5173,http://127.0.0.1:5173"

    @property
    def is_desktop(self) -> bool:
        return self.app_mode.lower() == "desktop"

    @property
    def cors_origin_list(self) -> list[str]:
        return [o.strip() for o in self.cors_origins.split(",") if o.strip()]


@lru_cache
def get_settings() -> Settings:
    os.environ.setdefault("APP_MODE", "desktop")
    os.environ.setdefault("VECTOR_BACKEND", "local")

    envs = _env_files()
    s = Settings(_env_file=envs if envs else None)
    if not s.llm_api_key:
        s.llm_api_key = _read_env_value("DEEPSEEK_API_KEY", envs)
    if not _read_env_value("LLM_BASE_URL", envs):
        s.llm_base_url = _read_env_value("DEEPSEEK_BASE_URL", envs) or s.llm_base_url
    if not _read_env_value("LLM_MODEL", envs):
        s.llm_model = _read_env_value("DEEPSEEK_MODEL", envs) or s.llm_model
    db = get_data_dir() / "dianzianli.db"
    s.database_url = f"sqlite+aiosqlite:///{db.as_posix()}"
    s.upload_dir = get_data_dir() / "uploads"
    s.export_dir = get_data_dir() / "exports"
    s.upload_dir.mkdir(parents=True, exist_ok=True)
    s.export_dir.mkdir(parents=True, exist_ok=True)
    return s


def normalize_llm_base_url(base_url: str) -> str:
    """OpenAI 兼容 base_url；DeepSeek 官方为 https://api.deepseek.com（无需 /v1）。"""
    url = (base_url or "").strip().rstrip("/")
    if url.endswith("/v1") and "deepseek.com" in url:
        url = url[: -len("/v1")]
    return url or "https://api.openai.com/v1"


def save_llm_config(api_key: str, base_url: str, model: str) -> None:
    base_url = normalize_llm_base_url(base_url)
    env_path = _configured_env_file() or (get_project_root() / ".env")
    env_path.parent.mkdir(parents=True, exist_ok=True)
    lines: list[str] = []
    if env_path.exists():
        lines = env_path.read_text(encoding="utf-8").splitlines()

    def _set(key: str, val: str) -> None:
        nonlocal lines
        prefix = f"{key}="
        found = False
        new_lines = []
        for line in lines:
            if line.strip().startswith(prefix):
                new_lines.append(f"{key}={val}")
                found = True
            else:
                new_lines.append(line)
        if not found:
            new_lines.append(f"{key}={val}")
        lines = new_lines

    _set("APP_MODE", "desktop")
    _set("VECTOR_BACKEND", "local")
    _set("LLM_API_KEY", api_key)
    _set("LLM_BASE_URL", base_url)
    _set("LLM_MODEL", model)
    env_path.write_text("\n".join(lines) + "\n", encoding="utf-8")
    os.environ["LLM_API_KEY"] = api_key
    os.environ["LLM_BASE_URL"] = base_url
    os.environ["LLM_MODEL"] = model
    get_settings.cache_clear()
    try:
        from app.core.llm import get_chat_llm, get_embeddings

        get_chat_llm.cache_clear()
        get_embeddings.cache_clear()
    except Exception:
        pass
