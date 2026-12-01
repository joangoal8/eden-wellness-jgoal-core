"""Routers package - API endpoint handlers."""
from core.routers.ai_agents_coach import router as ai_agents_coach_router
from core.routers.auth import router as auth_router
from core.routers.coach import router as coach_router
from core.routers.wellness import router as wellness_router
from core.routers.account import router as account_router
from core.routers.content import router as content_router
from core.routers.plans import router as plans_router
from core.routers.me import router as me_router

__all__ = [
    "ai_agents_coach_router",
    "auth_router",
    "coach_router",
    "me_router",
    "wellness_router",
    "account_router",
    "content_router",
    "plans_router",
]
