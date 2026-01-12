"""
Replays router - Parse, store, and manage Showdown replays.
"""
from datetime import datetime
from typing import Annotated, Any
from uuid import UUID

from fastapi import APIRouter, HTTPException, Query, status
from pydantic import BaseModel
from sqlalchemy import func, select

from core.models.replay import Replay, BattleEvent
from core.schemas.replay import (
    ReplayParseRequest,
    ReplayResponse,
    ReplayListResponse,
    ReplayListItem,
    ReplayTagsUpdate,
    PlayerData,
    PokemonData,
    ReplayAnalytics,
    TurnLogData,
    TurnEventData,
)
from core.services.showdown_parser import ShowdownParser
from core.utils.dependencies import CurrentUser, DBSession

router = APIRouter(prefix="/api/replays", tags=["replays"])


@router.post("", response_model=ReplayResponse, status_code=status.HTTP_201_CREATED)
async def store_and_parse_replay(
    request: ReplayParseRequest,
    session: DBSession,
    user: CurrentUser,
) -> ReplayResponse:
    """Parse a Pokémon Showdown replay URL and store it.
    
    Extracts complete team data including:
    - All 6 Pokemon with items, abilities, moves, Tera types
    - Leads (first 2 sent out)
    - Brought (all 4 brought to battle)
    - Turn-by-turn event log
    - Analytics
    
    Authentication is required to associate the replay with your account.
    """
    parser = ShowdownParser()
    
    try:
        parsed = await parser.parse(request.url)
    except Exception as e:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Failed to parse replay: {str(e)}"
        )
    finally:
        await parser.close()
    
    # Check if replay already exists
    existing = await session.execute(
        select(Replay).where(Replay.showdown_id == parsed.showdown_id)
    )
    if existing.scalar_one_or_none():
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="This replay has already been parsed"
        )
    
    # Convert turn logs to dict format
    turn_logs_data = [
        {
            "turn": tl.turn_number,
            "events": [
                {
                    "type": e.event_type,
                    "player": e.player,
                    "pokemon": e.pokemon,
                    "target": e.target,
                    "details": e.details,
                }
                for e in tl.events
            ]
        }
        for tl in parsed.turn_logs
    ]
    
    # Determine player perspective (p1 or p2) based on provided showdown name
    player_perspective = None
    if request.player_name:
        if parsed.p1.name.lower() == request.player_name.lower():
            player_perspective = "p1"
        elif parsed.p2.name.lower() == request.player_name.lower():
            player_perspective = "p2"
    
    # Create replay record with complete data
    replay = Replay(
        user_id=user["uid"],
        team_id=request.team_id,  # Link to team if provided
        player_name=request.player_name,  # Showdown username
        player_perspective=player_perspective,  # Auto-detected p1/p2
        showdown_id=parsed.showdown_id,
        url=request.url,
        format=parsed.format,
        p1_name=parsed.p1.name,
        p1_team=[
            {
                "species": p.species,
                "item": p.item,
                "ability": p.ability,
                "moves": p.moves,
                "tera_type": p.tera_type,
                "level": p.level,
                "gender": p.gender,
            }
            for p in parsed.p1.team
        ],
        p1_leads=parsed.p1.leads,
        p1_brought=parsed.p1.brought,
        p2_name=parsed.p2.name,
        p2_team=[
            {
                "species": p.species,
                "item": p.item,
                "ability": p.ability,
                "moves": p.moves,
                "tera_type": p.tera_type,
                "level": p.level,
                "gender": p.gender,
            }
            for p in parsed.p2.team
        ],
        p2_leads=parsed.p2.leads,
        p2_brought=parsed.p2.brought,
        winner=parsed.winner,
        turns=parsed.turns,
        turn_logs=turn_logs_data,
        analytics=parsed.analytics,
        rating_change=parsed.rating_change,
        uploaded_at=datetime.utcnow(),
    )
    
    session.add(replay)
    await session.flush()
    
    # Store key battle events for searchable queries
    for turn_log in parsed.turn_logs:
        for event in turn_log.events:
            # Only store significant events
            if event.event_type in ["switch", "move", "faint", "terastallize"]:
                battle_event = BattleEvent(
                    replay_id=replay.id,
                    turn=turn_log.turn_number,
                    event_type=event.event_type,
                    player=event.player or "",
                    pokemon=event.pokemon,
                    target=event.target,
                    details=event.details,
                )
                session.add(battle_event)
    
    await session.commit()
    await session.refresh(replay)
    
    # Process battle state for ML pipeline (normalized events, turn states, training rows)
    try:
        from core.services.event_parser import process_replay_state
        from core.services.training_exporter import export_training_rows
        
        await process_replay_state(session, replay.id)
        await export_training_rows(session, replay.id)
    except Exception as e:
        # Log error but don't fail the request - battle state is supplementary
        import logging
        logging.getLogger(__name__).warning(f"Battle state processing failed for {replay.id}: {e}")
    
    return _replay_to_response(replay)


@router.get("", response_model=ReplayListResponse)
async def list_replays(
    session: DBSession,
    user: CurrentUser,
    format: Annotated[str | None, Query(description="Filter by format")] = None,
    limit: Annotated[int, Query(ge=1, le=100)] = 20,
    offset: Annotated[int, Query(ge=0)] = 0,
) -> ReplayListResponse:
    """List the authenticated user's replays with pagination."""
    
    query = select(Replay).where(Replay.user_id == user["uid"])
    
    if format:
        query = query.where(Replay.format.ilike(f"%{format}%"))
    
    # Get total count
    count_query = select(func.count()).where(Replay.user_id == user["uid"])
    if format:
        count_query = count_query.where(Replay.format.ilike(f"%{format}%"))
    
    total_result = await session.execute(count_query)
    total = total_result.scalar() or 0
    
    # Get paginated results
    query = query.order_by(Replay.uploaded_at.desc()).offset(offset).limit(limit)
    result = await session.execute(query)
    replays = result.scalars().all()
    
    return ReplayListResponse(
        replays=[
            ReplayListItem(
                id=r.id,
                showdown_id=r.showdown_id,
                format=r.format,
                p1_name=r.p1_name,
                p2_name=r.p2_name,
                winner=r.winner,
                turns=r.turns,
                tags=r.tags or [],
                p1_leads=r.p1_leads or [],
                p2_leads=r.p2_leads or [],
                uploaded_at=r.uploaded_at,
            )
            for r in replays
        ],
        total=total,
        has_more=(offset + limit) < total,
    )


@router.get("/{replay_id}", response_model=ReplayResponse)
async def get_replay(
    replay_id: UUID,
    session: DBSession,
    user: CurrentUser,
) -> ReplayResponse:
    """Get a specific replay by ID."""
    
    result = await session.execute(
        select(Replay).where(
            Replay.id == replay_id,
            Replay.user_id == user["uid"]
        )
    )
    replay = result.scalar_one_or_none()
    
    if not replay:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Replay not found"
        )
    
    return _replay_to_response(replay)


@router.delete("/{replay_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_replay(
    replay_id: UUID,
    session: DBSession,
    user: CurrentUser,
) -> None:
    """Delete a replay."""
    
    result = await session.execute(
        select(Replay).where(
            Replay.id == replay_id,
            Replay.user_id == user["uid"]
        )
    )
    replay = result.scalar_one_or_none()
    
    if not replay:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Replay not found"
        )
    
    await session.delete(replay)
    await session.commit()


@router.patch("/{replay_id}/tags", response_model=ReplayResponse)
async def update_tags(
    replay_id: UUID,
    request: ReplayTagsUpdate,
    session: DBSession,
    user: CurrentUser,
) -> ReplayResponse:
    """Update tags for a replay."""
    
    result = await session.execute(
        select(Replay).where(
            Replay.id == replay_id,
            Replay.user_id == user["uid"]
        )
    )
    replay = result.scalar_one_or_none()
    
    if not replay:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Replay not found"
        )
    
    replay.tags = request.tags
    await session.commit()
    await session.refresh(replay)
    
    return _replay_to_response(replay)


class ReplayTeamUpdate(BaseModel):
    """Request to assign a replay to a team."""
    team_id: UUID | None = None  # Set to None to unassign


@router.patch("/{replay_id}/team", response_model=ReplayResponse)
async def assign_team(
    replay_id: UUID,
    request: ReplayTeamUpdate,
    session: DBSession,
    user: CurrentUser,
) -> ReplayResponse:
    """Assign or unassign a replay to/from a team.
    
    Use this to link replays to teams after they've been uploaded,
    enabling team-specific analytics.
    """
    
    result = await session.execute(
        select(Replay).where(
            Replay.id == replay_id,
            Replay.user_id == user["uid"]
        )
    )
    replay = result.scalar_one_or_none()
    
    if not replay:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Replay not found"
        )
    
    replay.team_id = request.team_id
    await session.commit()
    await session.refresh(replay)
    
    return _replay_to_response(replay)


def _replay_to_response(replay: Replay) -> ReplayResponse:
    """Convert a Replay model to ReplayResponse."""
    
    # Parse turn logs from stored JSONB
    turn_logs = []
    if replay.turn_logs:
        for tl in replay.turn_logs:
            turn_logs.append(TurnLogData(
                turn=tl.get("turn", 0),
                events=[
                    TurnEventData(
                        type=e.get("type", ""),
                        player=e.get("player"),
                        pokemon=e.get("pokemon"),
                        target=e.get("target"),
                        details=e.get("details", {}),
                    )
                    for e in tl.get("events", [])
                ]
            ))
    
    # Parse analytics
    analytics = None
    if replay.analytics:
        analytics = ReplayAnalytics(
            p1_faints=replay.analytics.get("p1_faints", 0),
            p2_faints=replay.analytics.get("p2_faints", 0),
            p1_remaining=replay.analytics.get("p1_remaining", 0),
            p2_remaining=replay.analytics.get("p2_remaining", 0),
            p1_tera=replay.analytics.get("p1_tera", {}),
            p2_tera=replay.analytics.get("p2_tera", {}),
            moves_used=replay.analytics.get("moves_used", {}),
        )
    
    return ReplayResponse(
        id=replay.id,
        showdown_id=replay.showdown_id,
        url=replay.url,
        format=replay.format,
        players={
            "p1": PlayerData(
                name=replay.p1_name,
                team=[
                    PokemonData(
                        species=p.get("species", ""),
                        item=p.get("item"),
                        ability=p.get("ability"),
                        moves=p.get("moves", []),
                        tera_type=p.get("tera_type"),
                        level=p.get("level", 50),
                        gender=p.get("gender"),
                    )
                    for p in (replay.p1_team or [])
                ],
                leads=replay.p1_leads or [],
                brought=replay.p1_brought or [],
            ),
            "p2": PlayerData(
                name=replay.p2_name,
                team=[
                    PokemonData(
                        species=p.get("species", ""),
                        item=p.get("item"),
                        ability=p.get("ability"),
                        moves=p.get("moves", []),
                        tera_type=p.get("tera_type"),
                        level=p.get("level", 50),
                        gender=p.get("gender"),
                    )
                    for p in (replay.p2_team or [])
                ],
                leads=replay.p2_leads or [],
                brought=replay.p2_brought or [],
            ),
        },
        winner=replay.winner,
        turns=replay.turns,
        turn_logs=turn_logs,
        tags=replay.tags or [],
        notes=replay.notes,
        analytics=analytics,
        rating_change=replay.rating_change or {},
        uploaded_at=replay.uploaded_at,
    )
