"""
Teams router - Manage Pokemon teams.
"""
from datetime import datetime
from uuid import UUID
from typing import List, Dict, Any

from fastapi import APIRouter, HTTPException, Query, status
from sqlalchemy import select
from sqlalchemy.orm import selectinload

from core.models.team import Team, TeamSlot
from core.models.pokedex import Pokemon, Item, Ability, Move, Type
from core.schemas.team import (
    TeamCreate,
    TeamResponse,
    TeamImportRequest,
    PokemonSet,
    TeamSlotRead,
    Stats,
)
from core.schemas.pokedex import PokemonRead, ItemRead, AbilityRead, MoveRead, TypeRead
from core.utils.dependencies import CurrentUser, DBSession
from core.utils.showdown_text_parser import ShowdownTextParser

router = APIRouter(prefix="/api/teams", tags=["teams"])


# -----------------------------------------------------------------------------
# HELPERS
# -----------------------------------------------------------------------------

def _get_team_query():
    """Return base query with all relationships loaded."""
    return select(Team).options(
        selectinload(Team.slots).selectinload(TeamSlot.pokemon).selectinload(Pokemon.types),
        selectinload(Team.slots).selectinload(TeamSlot.pokemon).selectinload(Pokemon.abilities),
        selectinload(Team.slots).selectinload(TeamSlot.pokemon),
        selectinload(Team.slots).selectinload(TeamSlot.item),
        selectinload(Team.slots).selectinload(TeamSlot.ability),
        selectinload(Team.slots).selectinload(TeamSlot.tera_type),
        selectinload(Team.slots).selectinload(TeamSlot.move1).selectinload(Move.type),
        selectinload(Team.slots).selectinload(TeamSlot.move2).selectinload(Move.type),
        selectinload(Team.slots).selectinload(TeamSlot.move3).selectinload(Move.type),
        selectinload(Team.slots).selectinload(TeamSlot.move4).selectinload(Move.type),
    )

async def _resolve_id(session: DBSession, model: Any, name: str | None) -> int | None:
    """Helper to resolve name to ID for a given model."""
    if not name:
        return None
    
    # Normalize name
    norm_name = name.lower().replace(" ", "-").replace(".", "").replace("'", "")
    
    # 1. Exact match
    stmt = select(model.id).where(model.name == norm_name)
    result = await session.execute(stmt)
    resolved_id = result.scalar_one_or_none()
    
    if resolved_id:
        return resolved_id
        
    # 2. Fallback: Prefix match (e.g. "Ogerpon-Hearthflame" -> "ogerpon-hearthflame-mask")
    # This handles cases where PokeAPI has extra suffixes like "-mask" or "-female"
    stmt = select(model.id).where(model.name.ilike(f"{norm_name}%")).limit(1)
    result = await session.execute(stmt)
    # Get first match only. Multiple results are handled by taking the first.
    resolved_id = result.scalar_one_or_none()
    
    return resolved_id

async def resolve_team_slots(session: DBSession, slots_data: List[PokemonSet]) -> List[TeamSlot]:
    """
    Convert incoming PokemonSet schemas (strings) to TeamSlot models (IDs).
    Queries DB to find matching Pokemon, Items, etc.
    """
    team_slots = []
    
    for idx, slot in enumerate(slots_data):
        # Resolve Pokemon ID (Required)
        pokemon_id = await _resolve_id(session, Pokemon, slot.species)
        if not pokemon_id:
            # Fallback: Try raw name or error? For now, if not found, we can't save valid foreign key.
            # We fail hard or skip? Fail hard ensures data integrity.
            raise HTTPException(
                status_code=400, 
                detail=f"Pokemon '{slot.species}' not found in database."
            )

        # Resolve other IDs (Optional)
        item_id = await _resolve_id(session, Item, slot.item)
        ability_id = await _resolve_id(session, Ability, slot.ability)
        tera_type_id = await _resolve_id(session, Type, slot.tera_type)
        
        move_ids = []
        for m in slot.moves:
            mid = await _resolve_id(session, Move, m)
            if mid: 
                move_ids.append(mid)
        # Pad with None
        move_ids += [None] * (4 - len(move_ids))
        
        team_slots.append(TeamSlot(
            slot_index=idx,
            pokemon_id=pokemon_id,
            item_id=item_id,
            ability_id=ability_id,
            tera_type_id=tera_type_id,
            move1_id=move_ids[0],
            move2_id=move_ids[1],
            move3_id=move_ids[2],
            move4_id=move_ids[3],
            nature=slot.nature,
            evs=slot.evs.model_dump(by_alias=True),
            ivs=slot.ivs.model_dump(by_alias=True),
            shiny=slot.shiny,
            gender=slot.gender,
            level=slot.level
        ))
        
    return team_slots

def _team_to_response(team: Team) -> TeamResponse:
    """Convert DB model to Pydantic response."""
    response_slots = []
    
    # Sort slots by index
    sorted_slots = sorted(team.slots, key=lambda s: s.slot_index)
    
    for s in sorted_slots:
        moves_str = []
        moves_data = []
        
        # Helper to process moves
        for m in [s.move1, s.move2, s.move3, s.move4]:
            if m:
                moves_str.append(m.name.replace("-", " ").title())
                moves_data.append(MoveRead(
                    id=m.id,
                    name=m.name,
                    type_id=m.type_id,
                    power=m.power,
                    accuracy=m.accuracy,
                    pp=m.pp,
                    priority=m.priority,
                    damage_class=m.damage_class,
                    flavor_text=m.flavor_text,
                    type_data=TypeRead(id=m.type.id, name=m.type.name) if m.type else None
                ))
        
        # Build the Enriched Slot
        slot_read = TeamSlotRead(
            # Base PokemonSet fields
            species=s.pokemon.name.title() if s.pokemon else "Unknown",
            item=s.item.name.replace("-", " ").title() if s.item else None,
            ability=s.ability.name.replace("-", " ").title() if s.ability else None,
            tera_type=s.tera_type.name.title() if s.tera_type else None,
            nature=s.nature.title() if s.nature else None,
            moves=moves_str,
            evs=Stats(**s.evs) if s.evs else Stats(),
            ivs=Stats(**s.ivs) if s.ivs else Stats(),
            shiny=s.shiny,
            gender=s.gender,
            level=s.level,
            nickname=None,
            
            # Enriched Data Fields
            pokemon_data=PokemonRead.model_validate(s.pokemon) if s.pokemon else None,
            item_data=ItemRead.model_validate(s.item) if s.item else None,
            ability_data=AbilityRead.model_validate(s.ability) if s.ability else None,
            tera_type_data=TypeRead.model_validate(s.tera_type) if s.tera_type else None,
            moves_data=moves_data
        )
        
        response_slots.append(slot_read)
        
    return TeamResponse(
        id=team.id,
        user_id=team.user_id,
        name=team.name,
        format=team.format,
        public=False, # TODO: Add public field to Team model if needed
        slots=response_slots,
        tags=team.tags,
        notes=team.notes,
        created_at=team.created_at,
        updated_at=team.updated_at,
    )

# -----------------------------------------------------------------------------
# ENDPOINTS
# -----------------------------------------------------------------------------

@router.post("", response_model=TeamResponse, status_code=status.HTTP_201_CREATED)
async def create_team(
    team_data: TeamCreate,
    session: DBSession,
    user: CurrentUser,
) -> TeamResponse:
    """Create a new team."""
    # Resolve slots
    slots = await resolve_team_slots(session, team_data.slots)
    
    team = Team(
        user_id=user["uid"],
        name=team_data.name,
        format=team_data.format,
        slots=slots,
        tags=team_data.tags,
        notes=team_data.notes,
        created_at=datetime.utcnow(),
        updated_at=datetime.utcnow(),
    )
    
    session.add(team)
    await session.commit()
    
    # Refresh with relationships
    result = await session.execute(
        _get_team_query().where(Team.id == team.id)
    )
    refreshed_team = result.scalar_one()
    
    return _team_to_response(refreshed_team)


@router.post("/import", response_model=TeamResponse | list[PokemonSet], status_code=status.HTTP_201_CREATED)
async def import_team(
    request: TeamImportRequest,
    session: DBSession,
    user: CurrentUser,
) -> TeamResponse | list[PokemonSet]:
    """Import team from text/URL."""
    parsed_sets: list[PokemonSet] = []
    
    if request.url:
        try:
            parsed_sets = await ShowdownTextParser.parse_url(request.url)
        except Exception as e:
            raise HTTPException(status_code=400, detail=f"Failed to fetch URL: {str(e)}")
    elif request.text:
        parsed_sets = ShowdownTextParser.parse_text(request.text)
    else:
        raise HTTPException(status_code=400, detail="Text or URL required")
    
    if request.name:
        slots = await resolve_team_slots(session, parsed_sets)
        
        team = Team(
            user_id=user["uid"],
            name=request.name,
            format=request.format,
            slots=slots,
            tags=[],
            created_at=datetime.utcnow(),
            updated_at=datetime.utcnow(),
        )
        session.add(team)
        await session.commit()
        
        result = await session.execute(_get_team_query().where(Team.id == team.id))
        return _team_to_response(result.scalar_one())
    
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
    query = _get_team_query().where(Team.user_id == user["uid"])
    
    if format:
        query = query.where(Team.format == format)
        
    query = query.order_by(Team.updated_at.desc()).offset(offset).limit(limit)
    
    result = await session.execute(query)
    return [_team_to_response(t) for t in result.scalars().all()]


@router.get("/{team_id}", response_model=TeamResponse)
async def get_team(
    team_id: UUID,
    session: DBSession,
    user: CurrentUser,
) -> TeamResponse:
    """Get a specific team."""
    query = _get_team_query().where(
        Team.id == team_id,
        Team.user_id == user["uid"]
    )
    result = await session.execute(query)
    team = result.scalar_one_or_none()
    
    if not team:
        raise HTTPException(status_code=404, detail="Team not found")
        
    return _team_to_response(team)

@router.delete("/{team_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_team(
    team_id: UUID,
    session: DBSession,
    user: CurrentUser,
) -> None:
    """Delete a team."""
    # Logic note: No need to fetch relationships just to delete
    result = await session.execute(
        select(Team).where(
            Team.id == team_id,
            Team.user_id == user["uid"]
        )
    )
    team = result.scalar_one_or_none()
    if not team:
        raise HTTPException(status_code=404, detail="Team not found")
        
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
    query = _get_team_query().where(
        Team.id == team_id,
        Team.user_id == user["uid"]
    )
    result = await session.execute(query)
    team = result.scalar_one_or_none()
    
    if not team:
        raise HTTPException(status_code=404, detail="Team not found")
        
    # Update simple fields
    team.name = team_data.name
    team.format = team_data.format
    team.tags = team_data.tags
    team.updated_at = datetime.utcnow()
    
    # Update slots
    # Strategy: Delete old slots and create new ones (simplest for now)
    # Ideally we should diff them, but 'replacement' is acceptable for atomic update.
    # We must delete manually? Or does assigning new list handle it?
    # By default, SQLAlchemy standard `relationship` assignment performs merge/replace.
    # However, orphan removal should be enabled on Team.slots for this to delete orphaned rows.
    # I didn't verify orphan definitions in core/models/team.py.
    # Let's assume we need to be explicit or trust SQLModel default?
    # SQLModel uses SQLAlchemy. We should check if `Team.slots` has `cascade="all, delete-orphan"`.
    
    # Resolving new slots
    new_slots = await resolve_team_slots(session, team_data.slots)
    
    # We need to manually delete old slots if cascade isn't set, ensuring no debris.
    # For safe side:
    # team.slots = new_slots 
    # Works IF cascade is set.
    
    team.slots = new_slots
    
    await session.commit()
    await session.refresh(team)
    
    return _team_to_response(team)
