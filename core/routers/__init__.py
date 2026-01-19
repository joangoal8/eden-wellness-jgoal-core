"""Routers package - API endpoint handlers."""
from core.routers.replays import router as replays_router
from core.routers.analytics import router as analytics_router
from core.routers.ai import router as ai_router
from core.routers.auth import router as auth_router
from core.routers.showdown_accounts import router as showdown_accounts_router
from core.routers.teams import router as teams_router
from core.routers.chat import router as chat_router
from core.routers.pokedex import router as pokedex_router
from core.routers.benchmarks import router as benchmarks_router
from core.routers.subscriptions import router as subscriptions_router
from core.routers.subscriptions import webhook_router
from core.routers.damage import router as damage_router
from core.routers.meta import router as meta_router
from core.routers.recommendations import router as recommendations_router

__all__ = [
    "replays_router",
    "analytics_router",
    "ai_router",
    "auth_router",
    "showdown_accounts_router",
    "teams_router",
    "chat_router",
    "pokedex_router",
    "benchmarks_router",
    "subscriptions_router",
    "webhook_router",
    "damage_router",
    "meta_router",
    "recommendations_router",
]


