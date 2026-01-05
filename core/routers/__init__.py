"""Routers package - API endpoint handlers."""
from core.routers.replays import router as replays_router
from core.routers.analytics import router as analytics_router
from core.routers.ai import router as ai_router
from core.routers.auth import router as auth_router
from core.routers.showdown_accounts import router as showdown_accounts_router

__all__ = [
    "replays_router",
    "analytics_router",
    "ai_router",
    "auth_router",
    "showdown_accounts_router",
]
