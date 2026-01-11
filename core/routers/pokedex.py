from typing import List, Optional
from fastapi import APIRouter, Depends, Query
from core.database import get_session
from core.utils.dependencies import DBSession
from core.services.pokedex import PokedexService
from core.schemas.pokedex import PokemonRead, ItemRead, MoveRead

router = APIRouter(prefix="/api/pokedex", tags=["pokedex"])

@router.get("/pokemon", response_model=List[PokemonRead])
async def list_pokemon(
    session: DBSession,
    skip: int = 0,
    limit: int = 20,
    search: Optional[str] = None,
):
    """
    List Pokémon with pagination and search.
    """
    return await PokedexService.get_pokemon_list(session, skip, limit, search)

@router.get("/items", response_model=List[ItemRead])
async def list_items(
    session: DBSession,
    skip: int = 0,
    limit: int = 50,
    category: Optional[str] = None,
    search: Optional[str] = None,
):
    """
    List competitive items.
    """
    return await PokedexService.get_items_list(session, skip, limit, category, search)

@router.get("/moves", response_model=List[MoveRead])
async def list_moves(
    session: DBSession,
    skip: int = 0,
    limit: int = 50,
    type_name: Optional[str] = Query(None, description="Filter by type (e.g. fire, water)"),
    damage_class: Optional[str] = Query(None, description="Filter by damage class (physical, special, status)"),
    search: Optional[str] = None,
    pokemon: Optional[str] = Query(None, description="Filter by Pokemon name to get its learnable moves"),
):
    """
    List moves with search and filtering.
    
    Use `pokemon` param to get moves a specific Pokemon can learn (requires pokemonmovelink populated).
    """
    moves = await PokedexService.get_moves_list(session, skip, limit, type_name, damage_class, search, pokemon)
    # Convert to MoveRead with type_data
    return [
        MoveRead(
            id=m.id,
            name=m.name,
            type_id=m.type_id,
            power=m.power,
            accuracy=m.accuracy,
            pp=m.pp,
            priority=m.priority,
            damage_class=m.damage_class,
            flavor_text=m.flavor_text,
            type_data={"id": m.type.id, "name": m.type.name} if m.type else None
        )
        for m in moves
    ]
