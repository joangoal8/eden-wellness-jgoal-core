"""Schemas package - Pydantic request/response DTOs."""
from core.schemas.replay import (
    ReplayParseRequest,
    ReplayResponse,
    ReplayListResponse,
    ReplayListItem,
    ReplayTagsUpdate,
    PokemonData,
    PlayerData,
    ReplayAnalytics,
    TurnLogData,
    TurnEventData,
)
from core.schemas.analytics import (
    AnalyticsSummary,
    LeadUsage,
    TeraUsage,
    MatchupAnalysis,
)
from core.schemas.auth import (
    UserRegistrationRequest,
    UserProfileResponse,
    UserProfileUpdateRequest,
    EmailVerificationStatus,
    AuthVerifyResponse,
)
from core.schemas.team import (
    TeamCreate,
    TeamImportRequest, 
    TeamResponse,
    PokemonSet,
    Stats,
)

__all__ = [
    "ReplayParseRequest",
    "ReplayResponse", 
    "ReplayListResponse",
    "ReplayListItem",
    "ReplayTagsUpdate",
    "PokemonData",
    "PlayerData",
    "ReplayAnalytics",
    "TurnLogData",
    "TurnEventData",
    "AnalyticsSummary",
    "LeadUsage",
    "TeraUsage",
    "MatchupAnalysis",
    "UserRegistrationRequest",
    "UserProfileResponse",
    "UserProfileUpdateRequest",
    "EmailVerificationStatus",
    "AuthVerifyResponse",
    "TeamCreate",
    "TeamImportRequest", 
    "TeamResponse",
    "PokemonSet",
    "Stats",
]
