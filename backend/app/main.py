from contextlib import asynccontextmanager, suppress
from pathlib import Path

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles

from app.api.router import api_router
from app.core.config import get_settings
from app.core.database import init_db
from app.core.paths import get_project_root
from app.services.tracker_automation_service import start_tracker_automation_scheduler


@asynccontextmanager
async def lifespan(app: FastAPI):
    await init_db()
    scheduler_task = start_tracker_automation_scheduler()
    try:
        yield
    finally:
        scheduler_task.cancel()
        with suppress(Exception):
            await scheduler_task


def create_app() -> FastAPI:
    settings = get_settings()
    app = FastAPI(
        title="科研文献分析与辅助生成系统",
        description="基于大模型与多智能体（LangGraph）的科研文献分析、实现提取、代码与讲解生成平台",
        version="1.0.0",
        lifespan=lifespan,
    )
    origins = settings.cors_origin_list + [
        "http://127.0.0.1:8765",
        "http://localhost:8765",
    ]
    app.add_middleware(
        CORSMiddleware,
        allow_origins=origins,
        allow_origin_regex=r"https?://(127\.0\.0\.1|localhost)(:\d+)?",
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
    )
    app.include_router(api_router, prefix="/api")

    dist = get_project_root() / "frontend" / "dist"
    if dist.is_dir():
        assets = dist / "assets"
        if assets.is_dir():
            app.mount("/assets", StaticFiles(directory=str(assets)), name="assets")

        @app.get("/{full_path:path}")
        async def spa_fallback(full_path: str):
            if full_path.startswith("api"):
                return {"detail": "Not Found"}
            target = dist / full_path
            if full_path and target.is_file():
                return FileResponse(target)
            index = dist / "index.html"
            if index.is_file():
                return FileResponse(index)
            return {"detail": "frontend not built"}

    return app


app = create_app()
