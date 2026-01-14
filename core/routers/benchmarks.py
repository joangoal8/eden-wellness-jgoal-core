"""
Benchmarks router - Access competitive VGC teams from tournaments.
"""
from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Query, HTTPException
from pydantic import BaseModel

from core.services.benchmark_service import BenchmarkService
from core.utils.dependencies import CurrentUser, DBSession


router = APIRouter(prefix="/api/benchmarks", tags=["benchmarks"])


# =============================================================================
# SCHEMAS
# =============================================================================

class PokemonSummary(BaseModel):
    """Summary of a Pokemon in a team."""
    species: str
    item: str | None = None


class BenchmarkTeamResponse(BaseModel):
    """Benchmark team response."""
    id: str
    source_id: str
    regulation: str
    description: str
    author_name: str
    pokepaste_url: str | None
    tournament: str | None
    placement: str | None
    date_shared: str | None
    pokemon_names: list[str]
    pokemon_items: list[str]
    has_ev_spreads: bool


class BenchmarkTeamDetailResponse(BenchmarkTeamResponse):
    """Detailed team response with full Pokemon data."""
    pokemon_details: list[dict]


class BenchmarkTeamsListResponse(BaseModel):
    """Paginated list of benchmark teams."""
    regulation: str
    total: int
    limit: int
    offset: int
    teams: list[BenchmarkTeamResponse]


class SyncResponse(BaseModel):
    """Sync operation response."""
    regulation: str
    created: int
    updated: int
    skipped: int
    total: int


# =============================================================================
# ENDPOINTS
# =============================================================================

@router.get("/{regulation}/teams", response_model=BenchmarkTeamsListResponse)
async def get_benchmark_teams(
    regulation: str,
    session: DBSession,
    user: CurrentUser,
    limit: Annotated[int, Query(ge=1, le=100)] = 50,
    offset: Annotated[int, Query(ge=0)] = 0,
) -> BenchmarkTeamsListResponse:
    """
    Get benchmark teams for a regulation.
    
    Valid regulations: I (Worlds 2025), H, G, F
    """
    service = BenchmarkService(session)
    
    teams = await service.get_teams(regulation, limit=limit, offset=offset)
    total = await service.count_teams(regulation)
    
    return BenchmarkTeamsListResponse(
        regulation=regulation.upper(),
        total=total,
        limit=limit,
        offset=offset,
        teams=[
            BenchmarkTeamResponse(
                id=str(t.id),
                source_id=t.source_id,
                regulation=t.regulation,
                description=t.description,
                author_name=t.author_name,
                pokepaste_url=t.pokepaste_url,
                tournament=t.tournament,
                placement=t.placement,
                date_shared=t.date_shared.isoformat() if t.date_shared else None,
                pokemon_names=t.pokemon_names,
                pokemon_items=t.pokemon_items,
                has_ev_spreads=t.has_ev_spreads,
            )
            for t in teams
        ],
    )


@router.get("/{regulation}/teams/{team_id}", response_model=BenchmarkTeamDetailResponse)
async def get_benchmark_team(
    regulation: str,
    team_id: str,
    session: DBSession,
    user: CurrentUser,
) -> BenchmarkTeamDetailResponse:
    """Get a single benchmark team with full details."""
    service = BenchmarkService(session)
    
    team = await service.get_team_by_id(team_id)
    
    if not team or team.regulation != regulation.upper():
        raise HTTPException(status_code=404, detail="Team not found")
    
    return BenchmarkTeamDetailResponse(
        id=str(team.id),
        source_id=team.source_id,
        regulation=team.regulation,
        description=team.description,
        author_name=team.author_name,
        pokepaste_url=team.pokepaste_url,
        tournament=team.tournament,
        placement=team.placement,
        date_shared=team.date_shared.isoformat() if team.date_shared else None,
        pokemon_names=team.pokemon_names,
        pokemon_items=team.pokemon_items,
        has_ev_spreads=team.has_ev_spreads,
        pokemon_details=team.pokemon_details or [],
    )


@router.post("/{regulation}/sync", response_model=SyncResponse)
async def sync_benchmark_teams(
    regulation: str,
    session: DBSession,
    user: CurrentUser,
    months_back: Annotated[int, Query(ge=1, le=12)] = 3,
    parse_pokepastes: Annotated[bool, Query()] = False,
) -> SyncResponse:
    """
    Sync benchmark teams from VGCPastes repository.
    
    Args:
        regulation: Regulation to sync (I, H, G, F)
        months_back: Only sync teams from last N months (default: 3)
        parse_pokepastes: If True, also fetch and parse Pokepaste URLs (slower)
    """
    service = BenchmarkService(session)
    
    try:
        result = await service.sync_regulation(
            regulation,
            months_back=months_back,
            parse_pokepastes=parse_pokepastes,
        )
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))
    
    return SyncResponse(
        regulation=regulation.upper(),
        created=result["created"],
        updated=result["updated"],
        skipped=result["skipped"],
        total=result["total"],
    )
