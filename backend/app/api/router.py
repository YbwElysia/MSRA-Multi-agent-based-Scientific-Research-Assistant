from fastapi import APIRouter

from app.api import (
    agents,
    artifacts,
    conversations,
    digests,
    librarian,
    papers,
    settings,
    subscriptions,
    system,
    tracker,
    tracker_automations,
)

api_router = APIRouter()
api_router.include_router(system.router, tags=["系统"])
api_router.include_router(settings.router, prefix="/settings", tags=["设置"])
api_router.include_router(tracker.router, prefix="/tracker", tags=["前沿跟踪"])
api_router.include_router(tracker_automations.router, prefix="/tracker/automations", tags=["前沿跟踪自动化"])
api_router.include_router(papers.router, prefix="/papers", tags=["文献"])
api_router.include_router(subscriptions.router, prefix="/subscriptions", tags=["前沿跟踪"])
api_router.include_router(agents.router, prefix="/agents", tags=["智能体任务"])
api_router.include_router(digests.router, prefix="/digests", tags=["日报周报"])
api_router.include_router(artifacts.router, prefix="/artifacts", tags=["生成成果"])
# ybw [2026-05-23]: 新增对话管理和 LibrarianAgent 路由
api_router.include_router(conversations.router, prefix="/conversations", tags=["对话管理"])
api_router.include_router(librarian.router, prefix="/librarian", tags=["资料管理"])
