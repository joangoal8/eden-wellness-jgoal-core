"""
VGC Meta Statistics API Router

Returns complete meta data enriched with Pokedex sprites.
Uses data.pkmn.cc for complete stats (items, moves, spreads for ALL Pokemon).
"""
from fastapi import APIRouter, Query, HTTPException
from pydantic import BaseModel
from sqlalchemy import select

from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from core.services.meta_service import MetaService
from core.utils.dependencies import CurrentUser, DBSession
from core.models.pokedex import Pokemon as PokemonModel, Item, Move, Type


router = APIRouter(prefix="/api/meta", tags=["meta"])


# =============================================================================
# SCHEMAS
# =============================================================================

class ItemMeta(BaseModel):
    item: str
    percent: str
    sprite_url: str | None = None

class MoveMeta(BaseModel):
    move: str
    percent: str
    type: str | None = None

class PokemonMetaFull(BaseModel):
    """Complete Pokemon meta data with sprites and stats."""
    name: str
    rank: int
    usage_percent: float
    
    # Types from our Pokedex
    types: list[str] = []
    
    # Base stats from our Pokedex
    stats: dict[str, int] = {}
    
    # Sprites from our Pokedex
    sprite_official: str | None = None
    sprite_icon: str | None = None
    pokemon_id: int | None = None
    
    # Complete meta data
    abilities: list[dict]
    items: list[ItemMeta]
    spreads: list[dict]
    teammates: list[dict]
    moves: list[MoveMeta]


class MetaFullResponse(BaseModel):
    """Complete meta response."""
    regulation: str
    rating: str
    data_month: str
    total_pokemon: int
    pokemon: list[PokemonMetaFull]


# =============================================================================
# NAME NORMALIZATION
# =============================================================================

PKMN_CC_TO_POKEDEX = {
    "urshifu-rapid-strike": "urshifu-rapid-strike",
    "urshifu": "urshifu-single-strike",
    "ogerpon-wellspring": "ogerpon-wellspring-mask",
    "ogerpon-hearthflame": "ogerpon-hearthflame-mask",
    "ogerpon-cornerstone": "ogerpon-cornerstone-mask",
    "indeedee-f": "indeedee-female",
    "indeedee-m": "indeedee-male",
    "tornadus": "tornadus-incarnate",
    "thundurus": "thundurus-incarnate",
    "landorus": "landorus-incarnate",
    "enamorus": "enamorus-incarnate",
}


def normalize_pokemon_name(name: str) -> str:
    """Convert pkmn.cc name to Pokedex format."""
    name_lower = name.lower().replace(" ", "-")
    return PKMN_CC_TO_POKEDEX.get(name_lower, name_lower)


def normalize_id(name: str) -> str:
    """Convert item/move name to ID format."""
    return name.lower().replace(" ", "-")


# =============================================================================
# ENDPOINTS
# =============================================================================

@router.get("/{regulation}")
async def get_meta(
    regulation: str,
    user: CurrentUser,
    session: DBSession,
    limit: int = Query(50, ge=1, le=100),
    rating: str = Query("1760"),
) -> MetaFullResponse:
    """
    Get complete VGC meta with sprites.
    
    Returns top Pokemon with ALL data:
    - Usage %, items, moves, abilities, spreads, teammates
    - Sprites from our Pokedex
    
    Single API call = complete data.
    """
    service = MetaService()
    
    try:
        pokemon_list = await service.get_pokemon_list(regulation.upper(), limit)
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Failed to fetch meta: {e}")
    
    
    # 1. Batch fetch Pokemon from Pokedex
    pokemon_names = [normalize_pokemon_name(p["name"]) for p in pokemon_list]
    result = await session.execute(
        select(PokemonModel)
        .options(selectinload(PokemonModel.types))
        .where(PokemonModel.name.in_(pokemon_names))
    )
    pokedex_data = {p.name: p for p in result.scalars().all()}
    
    # 2. Batch fetch Items and Moves
    all_item_slugs = set()
    all_move_slugs = set()
    for p in pokemon_list:
        for i in p.get("items", []):
            all_item_slugs.add(normalize_id(i["item"]))
        for m in p.get("moves", []):
            all_move_slugs.add(normalize_id(m["move"]))
            
    item_map = {}
    if all_item_slugs:
        result = await session.execute(select(Item).where(Item.name.in_(all_item_slugs)))
        item_map = {i.name: i for i in result.scalars().all()}
        
    move_map = {}
    if all_move_slugs:
        result = await session.execute(
            select(Move).options(selectinload(Move.type)).where(Move.name.in_(all_move_slugs))
        )
        move_map = {m.name: m for m in result.scalars().all()}
    
    # 3. Build response
    response_list = []
    for p in pokemon_list:
        normalized_name = normalize_pokemon_name(p["name"])
        db_pokemon = pokedex_data.get(normalized_name)
        
        # Enrich items
        items = []
        for i in p.get("items", []):
            item_slug = normalize_id(i["item"])
            db_item = item_map.get(item_slug)
            items.append(ItemMeta(
                item=i["item"],
                percent=i["percent"],
                sprite_url=db_item.sprite_url if db_item else None
            ))

        # Enrich moves
        moves = []
        for m in p.get("moves", []):
            move_slug = normalize_id(m["move"])
            db_move = move_map.get(move_slug)
            moves.append(MoveMeta(
                move=m["move"],
                percent=m["percent"],
                type=db_move.type.name if db_move and db_move.type else None
            ))
        
        response_list.append(PokemonMetaFull(
            name=p["name"],
            rank=p["rank"],
            usage_percent=round(p["usage_percent"], 2),
            # Types and stats from our Pokedex
            types=[t.name for t in db_pokemon.types] if db_pokemon and db_pokemon.types else [],
            stats={
                "hp": db_pokemon.hp,
                "atk": db_pokemon.attack,
                "def": db_pokemon.defense,
                "spa": db_pokemon.special_attack,
                "spd": db_pokemon.special_defense,
                "spe": db_pokemon.speed,
            } if db_pokemon else {},
            sprite_official=db_pokemon.sprite_official if db_pokemon else None,
            sprite_icon=db_pokemon.sprite_icon if db_pokemon else None,
            pokemon_id=db_pokemon.id if db_pokemon else None,
            abilities=p.get("abilities", []),
            items=items,
            spreads=p.get("spreads", []),
            teammates=p.get("teammates", []),
            moves=moves,
        ))
    
    return MetaFullResponse(
        regulation=regulation.upper(),
        rating=rating,
        data_month=service._get_date_string(),
        total_pokemon=len(response_list),
        pokemon=response_list,
    )


@router.get("/{regulation}/{pokemon}")
async def get_pokemon_meta(
    regulation: str,
    pokemon: str,
    user: CurrentUser,
    session: DBSession,
) -> PokemonMetaFull:
    """Get complete meta data for a specific Pokemon."""
    service = MetaService()
    
    try:
        pokemon_list = await service.get_pokemon_list(regulation.upper(), 100)
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Failed to fetch meta: {e}")
    
    # Find Pokemon
    pokemon_lower = pokemon.lower().replace("-", " ")
    p = None
    for entry in pokemon_list:
        name = entry["name"].lower().replace("-", " ")
        if name == pokemon_lower or pokemon_lower in name:
            p = entry
            break
    
    if not p:
        raise HTTPException(status_code=404, detail=f"Pokemon not found: {pokemon}")
    
    
    # 1. Fetch Pokemon details
    normalized_name = normalize_pokemon_name(p["name"])
    result = await session.execute(
        select(PokemonModel)
        .options(selectinload(PokemonModel.types))
        .where(PokemonModel.name == normalized_name)
    )
    db_pokemon = result.scalar_one_or_none()
    
    # 2. Fetch Items and Moves
    all_item_slugs = {normalize_id(i["item"]) for i in p.get("items", [])}
    all_move_slugs = {normalize_id(m["move"]) for m in p.get("moves", [])}
    
    item_map = {}
    if all_item_slugs:
        result = await session.execute(select(Item).where(Item.name.in_(all_item_slugs)))
        item_map = {i.name: i for i in result.scalars().all()}
        
    move_map = {}
    if all_move_slugs:
        result = await session.execute(
            select(Move).options(selectinload(Move.type)).where(Move.name.in_(all_move_slugs))
        )
        move_map = {m.name: m for m in result.scalars().all()}
        
    # Enrich items
    items = []
    for i in p.get("items", []):
        item_slug = normalize_id(i["item"])
        db_item = item_map.get(item_slug)
        items.append(ItemMeta(
            item=i["item"],
            percent=i["percent"],
            sprite_url=db_item.sprite_url if db_item else None
        ))

    # Enrich moves
    moves = []
    for m in p.get("moves", []):
        move_slug = normalize_id(m["move"])
        db_move = move_map.get(move_slug)
        moves.append(MoveMeta(
            move=m["move"],
            percent=m["percent"],
            type=db_move.type.name if db_move and db_move.type else None
        ))
    
    return PokemonMetaFull(
        name=p["name"],
        rank=p["rank"],
        usage_percent=round(p["usage_percent"], 2),
        types=[t.name for t in db_pokemon.types] if db_pokemon and db_pokemon.types else [],
        stats={
            "hp": db_pokemon.hp,
            "atk": db_pokemon.attack,
            "def": db_pokemon.defense,
            "spa": db_pokemon.special_attack,
            "spd": db_pokemon.special_defense,
            "spe": db_pokemon.speed,
        } if db_pokemon else {},
        sprite_official=db_pokemon.sprite_official if db_pokemon else None,
        sprite_icon=db_pokemon.sprite_icon if db_pokemon else None,
        pokemon_id=db_pokemon.id if db_pokemon else None,
        abilities=p.get("abilities", []),
        items=items,
        spreads=p.get("spreads", []),
        teammates=p.get("teammates", []),
        moves=moves,
    )
