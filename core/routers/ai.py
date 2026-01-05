"""
AI router - SSE streaming endpoints for AI-powered insights.
"""
import json
from typing import Annotated, Any
from uuid import UUID

from fastapi import APIRouter, HTTPException, Query, status
from pydantic import BaseModel
from sqlalchemy import select
from sse_starlette.sse import EventSourceResponse

from core.models.replay import Replay
from core.services.ai_insights import AIInsightsService
from core.utils.dependencies import CurrentUser, DBSession

router = APIRouter(prefix="/api/ai", tags=["ai"])


class TeamAnalysisRequest(BaseModel):
    """Request body for team analysis."""
    team: list[dict[str, Any]]
    provider: str | None = None  # 'openai', 'gemini', 'anthropic'


@router.get("/analyze-replay/{replay_id}")
async def analyze_replay(
    replay_id: UUID,
    session: DBSession,
    user: CurrentUser,
    provider: Annotated[str | None, Query()] = None,
) -> EventSourceResponse:
    """Stream AI analysis of a replay via SSE.
    
    Provides insights on key turning points, Tera effectiveness,
    lead matchups, and suggestions for improvement.
    
    Events:
    - `thinking`: Status updates during analysis
    - `chunk`: Streaming text chunks
    - `done`: Final result with full analysis
    """
    # Fetch replay
    result = await session.execute(
        select(Replay).where(Replay.id == replay_id, Replay.user_id == user["uid"])
    )
    replay = result.scalar_one_or_none()
    
    if not replay:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Replay not found"
        )
    
    # Convert to dict for AI service
    replay_data = {
        "format": replay.format,
        "turns": replay.turns,
        "winner": replay.winner,
        "players": {
            "p1": {
                "name": replay.p1_name,
                "team": replay.p1_team,
                "leads": replay.p1_leads,
            },
            "p2": {
                "name": replay.p2_name,
                "team": replay.p2_team,
                "leads": replay.p2_leads,
            },
        },
    }
    
    try:
        ai_service = AIInsightsService(provider)
    except ValueError as e:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=str(e)
        )
    
    async def event_generator():
        async for event in ai_service.stream_replay_analysis(replay_data):
            yield {
                "event": event["event"],
                "data": json.dumps(event["data"]),
            }
    
    return EventSourceResponse(event_generator())


@router.post("/team-analysis")
async def analyze_team(
    request: TeamAnalysisRequest,
    user: CurrentUser,
) -> EventSourceResponse:
    """Stream AI analysis of a team composition via SSE.
    
    Analyzes type coverage gaps, speed tiers, threat patterns,
    and team synergy.
    
    Events:
    - `thinking`: Status updates
    - `chunk`: Streaming text chunks
    - `done`: Final analysis
    """
    try:
        ai_service = AIInsightsService(request.provider)
    except ValueError as e:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=str(e)
        )
    
    async def event_generator():
        async for event in ai_service.stream_team_analysis(request.team):
            yield {
                "event": event["event"],
                "data": json.dumps(event["data"]),
            }
    
    return EventSourceResponse(event_generator())


@router.get("/predict-leads")
async def predict_leads(
    user: CurrentUser,
    session: DBSession,
    opponent_team: Annotated[str, Query(description="Comma-separated opponent Pokémon")],
    provider: Annotated[str | None, Query()] = None,
) -> EventSourceResponse:
    """Stream lead predictions based on opponent team via SSE.
    
    Uses historical data and team composition to predict
    likely opponent leads and recommend counter-leads.
    
    Events:
    - `thinking`: Analysis status
    - `chunk`: Streaming predictions
    - `done`: Final recommendations
    """
    # Parse opponent team
    opponent_pokemon = [p.strip() for p in opponent_team.split(",")]
    
    # Get historical data for these Pokemon
    # TODO: Enhance with actual historical matchup data
    historical_data = None
    
    try:
        ai_service = AIInsightsService(provider)
    except ValueError as e:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=str(e)
        )
    
    async def event_generator():
        async for event in ai_service.stream_lead_prediction(opponent_pokemon, historical_data):
            yield {
                "event": event["event"],
                "data": json.dumps(event["data"]),
            }
    
    return EventSourceResponse(event_generator())
