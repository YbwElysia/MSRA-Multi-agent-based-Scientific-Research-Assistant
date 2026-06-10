"""应用数据目录 — 开发环境与 PyInstaller 打包后均可用。"""

import os
import sys
from pathlib import Path


def _env_path(name: str) -> Path | None:
    raw = os.environ.get(name)
    if not raw:
        return None
    try:
        return Path(raw).expanduser().resolve()
    except OSError:
        return Path(raw).expanduser()


def get_project_root() -> Path:
    if getattr(sys, "frozen", False):
        return Path(sys.executable).resolve().parent
    # backend/app/core/paths.py -> 项目根 dianzianli
    root = Path(__file__).resolve().parents[3]
    if (root / "backend").is_dir():
        return root
    return Path.cwd()


def get_data_dir() -> Path:
    data = _env_path("DIANZI_DATA_DIR")
    if data is None:
        user_data = _env_path("DIANZI_USER_DATA")
        data = user_data / "data" if user_data else get_project_root() / "data"
    data.mkdir(parents=True, exist_ok=True)
    (data / "uploads").mkdir(exist_ok=True)
    (data / "exports").mkdir(exist_ok=True)
    (data / "rag_index").mkdir(exist_ok=True)
    return data


# ybw [2026-05-23]: 便捷常量，供 LibrarianAgent 等直接导入
UPLOADS_DIR: Path = get_data_dir() / "uploads"
EXPORTS_DIR: Path = get_data_dir() / "exports"
