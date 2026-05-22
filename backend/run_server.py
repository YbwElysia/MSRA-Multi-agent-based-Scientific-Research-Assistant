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

    port = int(os.environ.get("DIANZI_PORT", "8765"))
    uvicorn.run(
        "app.main:app",
        host="127.0.0.1",
        port=port,
        log_level="warning",
    )
