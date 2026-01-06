"""
Teams router - Manage Pokemon teams.
"""
from datetime import datetime
from uuid import UUID

from fastapi import APIRouter, HTTPException, Query, status
from sqlalchemy import select, func

from core.models.team import Team
from core.schemas.team import (
    TeamCreate,
    TeamResponse,
    TeamImportRequest,
    PokemonSet,
)
from core.utils.dependencies import CurrentUser, DBSession
from core.utils.showdown_text_parser import ShowdownTextParser

router = APIRouter(prefix="/api/teams", tags=["teams"])


@router.post("", response_model=TeamResponse, status_code=status.HTTP_201_CREATED)
async def create_team(
    team_data: TeamCreate,
    session: DBSession,
    user: CurrentUser,
) -> TeamResponse:
    """Create a new team."""
    team = Team(
        user_id=user["uid"],
        name=team_data.name,
        format=team_data.format,
        slots=[slot.model_dump() for slot in team_data.slots],
        tags=team_data.tags,
        created_at=datetime.utcnow(),
        updated_at=datetime.utcnow(),
    )
    
    session.add(team)
    await session.commit()
    await session.refresh(team)
    
    return _team_to_response(team)


@router.post("/import", response_model=TeamResponse | list[PokemonSet], status_code=status.HTTP_201_CREATED)
async def import_team(
    request: TeamImportRequest,
    session: DBSession,
    user: CurrentUser,
) -> TeamResponse | list[PokemonSet]:
    """
    Import team from Showdown text or Pokepaste URL.
    
    If `name` is provided: Parses AND saves the team, returns TeamResponse.
    If `name` is omitted: Only parses, returns list of PokemonSet for preview.
    """
    # Parse the team data
    parsed_sets: list[PokemonSet] = []
    
    if request.url:
        try:
            parsed_sets = await ShowdownTextParser.parse_url(request.url)
        except Exception as e:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail=f"Failed to fetch or parse URL: {str(e)}"
            )
    elif request.text:
        parsed_sets = ShowdownTextParser.parse_text(request.text)
    else:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Either 'text' or 'url' must be provided"
        )
    
    # If name is provided, save the team
    if request.name:
        team = Team(
            user_id=user["uid"],
            name=request.name,
            format=request.format,
            slots=[slot.model_dump() for slot in parsed_sets],
            tags=[],
            created_at=datetime.utcnow(),
            updated_at=datetime.utcnow(),
        )
        
        session.add(team)
        await session.commit()
        await session.refresh(team)
        
        return _team_to_response(team)
    
    # Otherwise, just return parsed sets for preview
    return parsed_sets


@router.get("", response_model=list[TeamResponse])
async def list_teams(
    session: DBSession,
    user: CurrentUser,
    format: str | None = None,
    limit: int = Query(20, ge=1, le=100),
    offset: int = Query(0, ge=0),
) -> list[TeamResponse]:
    """List user's teams."""
    query = select(Team).where(Team.user_id == user["uid"])
    
    if format:
        query = query.where(Team.format == format)
        
    query = query.order_by(Team.updated_at.desc()).offset(offset).limit(limit)
    
    result = await session.execute(query)
    teams = result.scalars().all()
    
    return [_team_to_response(t) for t in teams]


@router.get("/{team_id}", response_model=TeamResponse)
async def get_team(
    team_id: UUID,
    session: DBSession,
    user: CurrentUser,
) -> TeamResponse:
    """Get a specific team."""
    result = await session.execute(
        select(Team).where(
            Team.id == team_id,
            Team.user_id == user["uid"]
        )
    )
    team = result.scalar_one_or_none()
    
    if not team:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Team not found"
        )
        
    return _team_to_response(team)


@router.delete("/{team_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_team(
    team_id: UUID,
    session: DBSession,
    user: CurrentUser,
) -> None:
    """Delete a team."""
    result = await session.execute(
        select(Team).where(
            Team.id == team_id,
            Team.user_id == user["uid"]
        )
    )
    team = result.scalar_one_or_none()
    
    if not team:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Team not found"
        )
        
    await session.delete(team)
    await session.commit()


@router.put("/{team_id}", response_model=TeamResponse)
async def update_team(
    team_id: UUID,
    team_data: TeamCreate,
    session: DBSession,
    user: CurrentUser,
) -> TeamResponse:
    """Update a team."""
    result = await session.execute(
        select(Team).where(
            Team.id == team_id,
            Team.user_id == user["uid"]
        )
    )
    team = result.scalar_one_or_none()
    
    if not team:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Team not found"
        )
        
    team.name = team_data.name
    team.format = team_data.format
    team.slots = [slot.model_dump() for slot in team_data.slots]
    team.tags = team_data.tags
    team.updated_at = datetime.utcnow()
    
    await session.commit()
    await session.refresh(team)
    
    return _team_to_response(team)


def _team_to_response(team: Team) -> TeamResponse:
    """Convert DB model to Pydantic response."""
    return TeamResponse(
        id=team.id,
        user_id=team.user_id,
        name=team.name,
        format=team.format,
        slots=[PokemonSet(**slot) for slot in team.slots],
        tags=team.tags,
        created_at=team.created_at,
        updated_at=team.updated_at,
    )
