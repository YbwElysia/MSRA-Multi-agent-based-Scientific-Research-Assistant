from fastapi import APIRouter

from app.api import agents, artifacts, digests, papers, settings, subscriptions, system, tracker

api_router = APIRouter()
api_router.include_router(system.router, tags=["系统"])
api_router.include_router(settings.router, prefix="/settings", tags=["设置"])
api_router.include_router(tracker.router, prefix="/tracker", tags=["前沿跟踪"])
api_router.include_router(papers.router, prefix="/papers", tags=["文献"])
api_router.include_router(subscriptions.router, prefix="/subscriptions", tags=["前沿跟踪"])
api_router.include_router(agents.router, prefix="/agents", tags=["智能体任务"])
api_router.include_router(digests.router, prefix="/digests", tags=["日报周报"])
api_router.include_router(artifacts.router, prefix="/artifacts", tags=["生成成果"])
