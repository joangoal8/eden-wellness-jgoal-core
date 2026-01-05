"""
Analytics router - Aggregate statistics and matchup analysis.
"""
from typing import Annotated

from fastapi import APIRouter, Query

from core.schemas.analytics import AnalyticsSummary, MatchupAnalysis
from core.services.analytics import AnalyticsService
from core.utils.dependencies import CurrentUser, DBSession

router = APIRouter(prefix="/api/analytics", tags=["analytics"])


@router.get("/summary", response_model=AnalyticsSummary)
async def get_summary(
    session: DBSession,
    user: CurrentUser,
    format: Annotated[str | None, Query()] = None,
) -> AnalyticsSummary:
    """Get aggregate analytics summary for the authenticated user.
    
    Returns win rate, lead usage, Tera patterns, and opponent trends.
    Optionally filter by format (e.g., 'gen9vgc2026').
    """
    service = AnalyticsService(session)
    return await service.get_summary(user["uid"], format_filter=format)


@router.get("/matchups", response_model=MatchupAnalysis)
async def get_matchups(
    session: DBSession,
    user: CurrentUser,
    pokemon: Annotated[str, Query(description="Pokémon to analyze matchups against")],
) -> MatchupAnalysis:
    """Analyze your performance against a specific Pokémon.
    
    Shows win rate, common leads used, and opponent's common partners.
    """
    service = AnalyticsService(session)
    return await service.get_matchup(user["uid"], pokemon)
