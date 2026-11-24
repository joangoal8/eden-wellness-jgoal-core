"""Routers package - API endpoint handlers."""
from core.routers.auth import router as auth_router
from core.routers.chat import router as chat_router

__all__ = [
    "auth_router",
    "chat_router",
]
