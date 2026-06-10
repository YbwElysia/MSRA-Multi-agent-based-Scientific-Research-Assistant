"""桌面/Electron 内置 API 服务入口。"""
import os
import sys
from pathlib import Path

BACKEND = Path(__file__).resolve().parent
ROOT = BACKEND.parent
os.chdir(ROOT)
sys.path.insert(0, str(BACKEND))
os.environ.setdefault("APP_MODE", "desktop")
os.environ.setdefault("VECTOR_BACKEND", "local")

if __name__ == "__main__":
    import uvicorn
    from app.core.config import _env_files
    from app.core.paths import get_data_dir

    port = int(os.environ.get("DIANZI_PORT", "8765"))
    print(f"[desktop] data_dir={get_data_dir()}", flush=True)
    print(f"[desktop] env_files={list(_env_files())}", flush=True)
    uvicorn.run(
        "app.main:app",
        host="127.0.0.1",
        port=port,
        log_level="warning",
    )
