"""
Benchmarks router - Access competitive VGC teams from tournaments.

Returns teams with normalized slots containing Pokedex references.
Admin/sync operations moved to scripts/sync_benchmark_teams.py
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

class MoveResponse(BaseModel):
    """Move in a slot."""
    id: int
    name: str
    type: str | None = None


class SlotResponse(BaseModel):
    """A Pokemon slot in a benchmark team."""
    slot_index: int
    
    # Pokemon info
    pokemon_id: int
    pokemon_name: str
    sprite_official: str | None = None
    sprite_icon: str | None = None
    
    # Item
    item_id: int | None = None
    item_name: str | None = None
    item_sprite_url: str | None = None
    
    # Ability
    ability_id: int | None = None
    ability_name: str | None = None
    
    # Tera Type
    tera_type_id: int | None = None
    tera_type_name: str | None = None
    
    # Moves
    moves: list[MoveResponse]
    
    # Stats
    nature: str | None = None
    evs: dict[str, int]
    ivs: dict[str, int]


class BenchmarkTeamResponse(BaseModel):
    """Benchmark team with full slot details."""
    id: str
    regulation: str
    description: str
    author_name: str
    pokepaste_url: str | None
    tournament: str | None
    placement: str | None
    date_shared: str | None
    has_ev_spreads: bool
    slots: list[SlotResponse]


class BenchmarkTeamListItem(BaseModel):
    """Team in list view (summary without full slot details)."""
    id: str
    regulation: str
    description: str
    author_name: str
    pokepaste_url: str | None
    tournament: str | None
    placement: str | None
    date_shared: str | None
    has_ev_spreads: bool
    pokemon_summary: list[dict]  # [{name, item, sprite}]


class BenchmarkTeamsListResponse(BaseModel):
    """Paginated list of benchmark teams."""
    regulation: str
    total: int
    limit: int
    offset: int
    teams: list[BenchmarkTeamListItem]


# =============================================================================
# HELPER FUNCTIONS
# =============================================================================

def slot_to_response(slot) -> SlotResponse:
    """Convert BenchmarkTeamSlot to SlotResponse."""
    moves = []
    for move in [slot.move1, slot.move2, slot.move3, slot.move4]:
        if move:
            moves.append(MoveResponse(
                id=move.id, 
                name=move.name,
                type=move.type.name if move.type else None
            ))
    
    return SlotResponse(
        slot_index=slot.slot_index,
        pokemon_id=slot.pokemon_id,
        pokemon_name=slot.pokemon.name if slot.pokemon else "Unknown",
        sprite_official=slot.pokemon.sprite_official if slot.pokemon else None,
        sprite_icon=slot.pokemon.sprite_icon if slot.pokemon else None,
        item_id=slot.item_id,
        item_name=slot.item.name if slot.item else None,
        item_sprite_url=slot.item.sprite_url if slot.item else None,
        ability_id=slot.ability_id,
        ability_name=slot.ability.name if slot.ability else None,
        tera_type_id=slot.tera_type_id,
        tera_type_name=slot.tera_type.name if slot.tera_type else None,
        moves=moves,
        nature=slot.nature,
        evs=slot.evs or {},
        ivs=slot.ivs or {},
    )


def team_list_summary(team) -> list[dict]:
    """Create Pokemon summary for list view."""
    return [
        {
            "name": s.pokemon.name if s.pokemon else "Unknown",
            "item": s.item.name if s.item else None,
            "sprite": s.pokemon.sprite_official if s.pokemon else None,
        }
        for s in sorted(team.slots, key=lambda x: x.slot_index)
    ]


# =============================================================================
# PUBLIC ENDPOINTS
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
    
    Returns parsed teams with Pokemon summaries.
    Valid regulations: I (Worlds 2025), H, G, F
    """
    service = BenchmarkService(session)
    
    teams = await service.get_teams_with_slots(
        regulation, limit=limit, offset=offset, parsed_only=False
    )
    total = await service.count_teams(regulation)
    
    return BenchmarkTeamsListResponse(
        regulation=regulation.upper(),
        total=total,
        limit=limit,
        offset=offset,
        teams=[
            BenchmarkTeamListItem(
                id=str(t.id),
                regulation=t.regulation,
                description=t.description,
                author_name=t.author_name,
                pokepaste_url=t.pokepaste_url,
                tournament=t.tournament,
                placement=t.placement,
                date_shared=t.date_shared.isoformat() if t.date_shared else None,
                has_ev_spreads=t.has_ev_spreads,
                pokemon_summary=team_list_summary(t),
            )
            for t in teams
        ],
    )


@router.get("/{regulation}/teams/{team_id}", response_model=BenchmarkTeamResponse)
async def get_benchmark_team(
    regulation: str,
    team_id: str,
    session: DBSession,
    user: CurrentUser,
) -> BenchmarkTeamResponse:
    """
    Get a single benchmark team with full slot details.
    
    Returns Pokemon with moves, items, abilities, EVs, etc.
    """
    service = BenchmarkService(session)
    
    try:
        uuid = UUID(team_id)
    except ValueError:
        raise HTTPException(status_code=400, detail="Invalid team ID format")
    
    team = await service.get_team_with_slots(uuid)
    
    if not team or team.regulation != regulation.upper():
        raise HTTPException(status_code=404, detail="Team not found")
    
    return BenchmarkTeamResponse(
        id=str(team.id),
        regulation=team.regulation,
        description=team.description,
        author_name=team.author_name,
        pokepaste_url=team.pokepaste_url,
        tournament=team.tournament,
        placement=team.placement,
        date_shared=team.date_shared.isoformat() if team.date_shared else None,
        has_ev_spreads=team.has_ev_spreads,
        slots=[slot_to_response(s) for s in sorted(team.slots, key=lambda x: x.slot_index)],
    )
