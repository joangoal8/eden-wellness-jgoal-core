"""
Analytics router - Aggregate statistics and matchup analysis.
"""
from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Query
from pydantic import BaseModel

from core.schemas.analytics import AnalyticsSummary, MatchupAnalysis
from core.services.analytics import AnalyticsService
from core.utils.dependencies import CurrentUser, DBSession

router = APIRouter(prefix="/api/analytics", tags=["analytics"])


@router.get("/summary", response_model=AnalyticsSummary)
async def get_summary(
    session: DBSession,
    user: CurrentUser,
    format: Annotated[str | None, Query()] = None,
    team_id: Annotated[UUID | None, Query(description="Filter by team ID")] = None,
) -> AnalyticsSummary:
    """Get aggregate analytics summary for the authenticated user.
    
    Returns win rate, lead usage, Tera patterns, and opponent trends.
    Optionally filter by format and/or team.
    """
    service = AnalyticsService(session)
    return await service.get_summary(user["uid"], format_filter=format, team_id=str(team_id) if team_id else None)


@router.get("/team/{team_id}", response_model=AnalyticsSummary)
async def get_team_analytics(
    team_id: UUID,
    session: DBSession,
    user: CurrentUser,
    format: Annotated[str | None, Query()] = None,
) -> AnalyticsSummary:
    """Get analytics for a specific team.
    
    Use this to measure performance of a specific team composition
    for competition preparation.
    """
    service = AnalyticsService(session)
    return await service.get_summary(user["uid"], format_filter=format, team_id=str(team_id))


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


# =============================================================================
# LEAD ANALYTICS
# =============================================================================

from core.schemas.analytics import (
    LeadAnalyticsSummaryResponse,
    LeadPairResponse,
    LeadMatchupResponse,
    LeadRecommendationResponse,
)
from core.services.lead_analytics import LeadAnalyticsService, ReplayLeadData
from core.models.replay import Replay
from sqlalchemy import select


async def _get_lead_data(session, user_id: str, format_filter: str | None = None) -> list[ReplayLeadData]:
    """
    Fetch replay lead data for user.
    
    Perspective Detection Logic:
    1. Use explicit player_perspective if set
    2. Match player_name (case-insensitive, fuzzy) against p1_name/p2_name
    3. Skip if we can't determine perspective (would mix up leads)
    """
    query = select(Replay).where(Replay.user_id == user_id)
    
    if format_filter:
        query = query.where(Replay.format.ilike(f"%{format_filter}%"))
    
    result = await session.execute(query)
    replays = result.scalars().all()
    
    lead_data = []
    skipped_count = 0
    
    for replay in replays:
        # Step 1: Try explicit player_perspective
        perspective = replay.player_perspective
        
        # Step 2: If not set, try to infer from player_name
        if not perspective and replay.player_name:
            player_lower = replay.player_name.lower().strip()
            p1_lower = replay.p1_name.lower().strip() if replay.p1_name else ""
            p2_lower = replay.p2_name.lower().strip() if replay.p2_name else ""
            
            # Exact match
            if player_lower == p1_lower:
                perspective = "p1"
            elif player_lower == p2_lower:
                perspective = "p2"
            # Partial match (username contained in display name)
            elif player_lower in p1_lower or p1_lower in player_lower:
                perspective = "p1"
            elif player_lower in p2_lower or p2_lower in player_lower:
                perspective = "p2"
        
        # Skip if we still can't determine perspective
        if not perspective:
            skipped_count += 1
            continue
        
        # Extract leads based on perspective
        if perspective == "p1":
            my_leads = replay.p1_leads
            opp_leads = replay.p2_leads
            won = replay.winner == "p1"
        else:
            my_leads = replay.p2_leads
            opp_leads = replay.p1_leads
            won = replay.winner == "p2"
        
        if my_leads and opp_leads:
            lead_data.append(ReplayLeadData(
                replay_id=str(replay.id),
                my_leads=my_leads,
                opp_leads=opp_leads,
                won=won,
                format=replay.format,
            ))
    
    # Log diagnostic info if replays were skipped
    if skipped_count > 0:
        import logging
        logging.getLogger(__name__).info(
            f"Lead analytics: {len(lead_data)} replays used, {skipped_count} skipped (no player_perspective)"
        )
    
    return lead_data


@router.get("/leads", response_model=LeadAnalyticsSummaryResponse)
async def get_lead_analytics(
    session: DBSession,
    user: CurrentUser,
    format: Annotated[str | None, Query(description="Filter by format")] = None,
) -> LeadAnalyticsSummaryResponse:
    """Get comprehensive lead pair analytics.
    
    Returns:
    - Best/worst lead pairs by win rate
    - Most used leads
    - Underperforming leads (high usage, low win rate)
    - Problematic lead matchups
    - Synergy scores (pairs that work better together)
    """
    lead_data = await _get_lead_data(session, user["uid"], format)
    
    if not lead_data:
        return LeadAnalyticsSummaryResponse(
            best_lead_pairs=[],
            worst_lead_pairs=[],
            most_used_leads=[],
            underperforming_leads=[],
            problematic_matchups=[],
            synergy_scores=[],
            total_games_analyzed=0,
        )
    
    service = LeadAnalyticsService(min_sample_size=2)
    summary = service.get_full_summary(lead_data)
    
    return LeadAnalyticsSummaryResponse(
        best_lead_pairs=[
            LeadPairResponse(
                lead_a=p.lead_a,
                lead_b=p.lead_b,
                wins=p.wins,
                total_games=p.total_games,
                win_rate=p.win_rate,
            ) for p in summary.best_lead_pairs
        ],
        worst_lead_pairs=[
            LeadPairResponse(
                lead_a=p.lead_a,
                lead_b=p.lead_b,
                wins=p.wins,
                total_games=p.total_games,
                win_rate=p.win_rate,
            ) for p in summary.worst_lead_pairs
        ],
        most_used_leads=[
            LeadPairResponse(
                lead_a=p.lead_a,
                lead_b=p.lead_b,
                wins=p.wins,
                total_games=p.total_games,
                win_rate=p.win_rate,
            ) for p in summary.most_used_leads
        ],
        underperforming_leads=[
            {
                "pokemon": p.pokemon,
                "wins": p.wins,
                "total_games": p.total_games,
                "win_rate": p.win_rate,
            } for p in summary.underperforming_leads
        ],
        problematic_matchups=[
            LeadMatchupResponse(
                my_leads=[m.my_lead_a, m.my_lead_b],
                opponent_leads=[m.opp_lead_a, m.opp_lead_b],
                wins=m.wins,
                total_games=m.total_games,
                win_rate=m.win_rate,
            ) for m in summary.lead_matchups
        ],
        synergy_scores=[
            {
                "lead_a": s.lead_a,
                "lead_b": s.lead_b,
                "combined_win_rate": s.combined_win_rate,
                "individual_avg_win_rate": s.individual_avg_win_rate,
                "synergy_score": s.synergy_score,
                "sample_size": s.sample_size,
            } for s in summary.synergy_scores
        ],
        total_games_analyzed=summary.total_games_analyzed,
    )


@router.get("/leads/recommendation", response_model=LeadRecommendationResponse)
async def get_lead_recommendation(
    session: DBSession,
    user: CurrentUser,
    opponent_pokemon: Annotated[str, Query(description="Opponent Pokemon to get lead recommendation for")],
    format: Annotated[str | None, Query(description="Filter by format")] = None,
) -> LeadRecommendationResponse:
    """Get AI-powered lead recommendation when facing a specific Pokemon.
    
    Returns the best lead pair to use based on your historical data.
    If no recommendation is available, returns an empty result with a helpful message.
    """
    lead_data = await _get_lead_data(session, user["uid"], format)
    
    if not lead_data:
        return LeadRecommendationResponse(
            context=f"When facing {opponent_pokemon}",
            recommended_leads=[],
            win_rate=0.0,
            sample_size=0,
            reasoning="No replay data available. Add more replays to get recommendations.",
        )
    
    service = LeadAnalyticsService(min_sample_size=2)
    recommendation = service.get_lead_recommendation(lead_data, opponent_pokemon)
    
    if not recommendation:
        return LeadRecommendationResponse(
            context=f"When facing {opponent_pokemon}",
            recommended_leads=[],
            win_rate=0.0,
            sample_size=0,
            reasoning=f"No games found against {opponent_pokemon}. Check spelling or add more replays.",
        )
    
    return LeadRecommendationResponse(
        context=recommendation.context,
        recommended_leads=list(recommendation.recommended_leads),
        win_rate=recommendation.win_rate,
        sample_size=recommendation.sample_size,
        reasoning=recommendation.reasoning,
    )


# =============================================================================
# DEBUG / DIAGNOSTIC ENDPOINTS
# =============================================================================

class ReplayPerspectiveDiagnostic(BaseModel):
    """Diagnostic info for a single replay's perspective detection."""
    replay_id: str
    p1_name: str
    p2_name: str
    player_name: str | None
    player_perspective: str | None
    detected_as: str
    leads_used: list[str]


class PerspectiveDiagnosticsResponse(BaseModel):
    """Full diagnostics response."""
    total_replays: int
    with_perspective: int
    without_perspective: int
    replays: list[ReplayPerspectiveDiagnostic]


@router.get("/leads/diagnostics", response_model=PerspectiveDiagnosticsResponse)
async def get_lead_diagnostics(
    session: DBSession,
    user: CurrentUser,
    limit: Annotated[int, Query(description="Max replays to return", ge=1, le=500)] = 50,
) -> PerspectiveDiagnosticsResponse:
    """
    Debug endpoint to diagnose player perspective detection.
    
    Shows which replays have perspective set, which are being skipped,
    and what leads are being attributed to you.
    """
    query = select(Replay).where(Replay.user_id == user["uid"]).limit(limit)
    result = await session.execute(query)
    replays = result.scalars().all()
    
    diagnostics = []
    with_perspective = 0
    without_perspective = 0
    
    for replay in replays:
        # Determine perspective using same logic as _get_lead_data
        perspective = replay.player_perspective
        detected_as = "explicit" if perspective else "none"
        
        if not perspective and replay.player_name:
            player_lower = replay.player_name.lower().strip()
            p1_lower = replay.p1_name.lower().strip() if replay.p1_name else ""
            p2_lower = replay.p2_name.lower().strip() if replay.p2_name else ""
            
            if player_lower == p1_lower:
                perspective = "p1"
                detected_as = "exact_match"
            elif player_lower == p2_lower:
                perspective = "p2"
                detected_as = "exact_match"
            elif player_lower in p1_lower or p1_lower in player_lower:
                perspective = "p1"
                detected_as = "partial_match"
            elif player_lower in p2_lower or p2_lower in player_lower:
                perspective = "p2"
                detected_as = "partial_match"
        
        if perspective:
            with_perspective += 1
            leads_used = replay.p1_leads if perspective == "p1" else replay.p2_leads
        else:
            without_perspective += 1
            leads_used = []
        
        diagnostics.append(ReplayPerspectiveDiagnostic(
            replay_id=str(replay.id),
            p1_name=replay.p1_name or "",
            p2_name=replay.p2_name or "",
            player_name=replay.player_name,
            player_perspective=replay.player_perspective,
            detected_as=detected_as if perspective else "skipped",
            leads_used=leads_used or [],
        ))
    
    return PerspectiveDiagnosticsResponse(
        total_replays=len(replays),
        with_perspective=with_perspective,
        without_perspective=without_perspective,
        replays=diagnostics,
    )
