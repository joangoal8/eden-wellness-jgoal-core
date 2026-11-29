"""Routers package - API endpoint handlers."""
from core.routers.auth import router as auth_router
from core.routers.chat import router as chat_router
from core.routers.wellness import router as wellness_router
from core.routers.account import router as account_router
from core.routers.content import router as content_router
from core.routers.plans import router as plans_router

__all__ = [
    "auth_router",
    "chat_router",
    "wellness_router",
    "account_router",
    "content_router",
    "plans_router",
]
