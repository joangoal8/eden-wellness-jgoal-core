"""
Damage Calculator API Router - VGC Optimized

Provides REST API endpoints for VGC damage calculations with:
- Auto-lookup of Pokemon and Move data from Pokedex
- Proper stat calculation from EVs/IVs/Nature
- 2v2 damage matrix for VGC doubles
"""
from typing import Annotated
from fastapi import APIRouter, Query, HTTPException
from pydantic import BaseModel
from sqlalchemy import select
from sqlalchemy.orm import selectinload

from core.services.damage_calculator import (
    DamageCalculator,
    Pokemon,
    Move,
    Field,
    calculate_all_stats,
)
from core.models.pokedex import Pokemon as PokemonModel, Move as MoveModel, Type
from core.utils.dependencies import CurrentUser, DBSession


router = APIRouter(prefix="/api/damage", tags=["damage"])


# =============================================================================
# SCHEMAS
# =============================================================================

class PokemonSetInput(BaseModel):
    """Pokemon set for damage calculation."""
    species: str                          # Name to lookup in Pokedex
    level: int = 50
    
    # Stats configuration
    evs: dict[str, int] = {}              # {"hp": 252, "spa": 252, "spe": 4}
    ivs: dict[str, int] = {}              # {"atk": 0} - defaults to 31
    nature: str | None = None             # "Timid", "Modest", etc.
    
    # Current battle state
    current_hp_percent: float = 100.0
    
    # Tera
    tera_type: str | None = None
    is_terastallized: bool = False
    
    # Set config
    ability: str | None = None
    item: str | None = None
    moves: list[str] = []                 # Move names to lookup
    
    # Battle modifiers
    status: str | None = None             # burn, paralysis, etc.
    stat_boosts: dict[str, int] = {}      # {"atk": 1, "spa": -1}


class FieldInput(BaseModel):
    """Field conditions."""
    weather: str | None = None            # sun, rain, sand, snow
    terrain: str | None = None            # electric, grassy, psychic, misty
    screens: list[str] = []               # ["reflect", "light-screen", "aurora-veil"]
    has_helping_hand: bool = False
    has_friend_guard: bool = False
    active_abilities: list[str] = []      # ["tablets-of-ruin", "sword-of-ruin"]
    is_doubles: bool = True


class DamageRequest(BaseModel):
    """VGC damage calculation request."""
    attackers: list[PokemonSetInput]      # 1-2 Pokemon
    defenders: list[PokemonSetInput]      # 1-2 Pokemon
    field: FieldInput | None = None


class MoveDamageResult(BaseModel):
    """Damage result for a single move."""
    move_name: str
    move_type: str
    category: str
    is_spread: bool
    min_damage: int
    max_damage: int
    min_percent: float
    max_percent: float
    ohko_chance: float
    twohko_chance: float
    rolls: list[int]
    summary: str


class MatchupResult(BaseModel):
    """Damage results for one attacker vs one defender."""
    attacker: str
    attacker_item: str | None
    defender: str
    defender_hp: int
    moves: list[MoveDamageResult]


class DamageResponse(BaseModel):
    """Complete damage matrix response."""
    matchups: list[MatchupResult]


# =============================================================================
# HELPER FUNCTIONS
# =============================================================================

def normalize_name(name: str) -> str:
    """Normalize Pokemon/Move name for DB lookup."""
    return name.lower().replace(" ", "-").replace("'", "").strip()


async def lookup_pokemon(session, species: str) -> PokemonModel | None:
    """Lookup Pokemon from Pokedex by name."""
    slug = normalize_name(species)
    result = await session.execute(
        select(PokemonModel)
        .options(selectinload(PokemonModel.types))
        .where(PokemonModel.name == slug)
    )
    pokemon = result.scalar_one_or_none()
    
    if not pokemon:
        # Try partial match
        result = await session.execute(
            select(PokemonModel)
            .options(selectinload(PokemonModel.types))
            .where(PokemonModel.name.ilike(f"%{slug}%"))
            .limit(1)
        )
        pokemon = result.scalar_one_or_none()
    
    return pokemon


async def lookup_move(session, move_name: str) -> MoveModel | None:
    """Lookup Move from Pokedex by name."""
    slug = normalize_name(move_name)
    result = await session.execute(
        select(MoveModel)
        .options(selectinload(MoveModel.type))
        .where(MoveModel.name == slug)
    )
    move = result.scalar_one_or_none()
    
    if not move:
        # Try partial match
        result = await session.execute(
            select(MoveModel)
            .options(selectinload(MoveModel.type))
            .where(MoveModel.name.ilike(f"%{slug}%"))
            .limit(1)
        )
        move = result.scalar_one_or_none()
    
    return move


# Spread moves in VGC (target multiple opponents)
SPREAD_MOVES = {
    "earthquake", "surf", "discharge", "heat-wave", "blizzard", "rock-slide",
    "sludge-wave", "dazzling-gleam", "hyper-voice", "muddy-water", "eruption",
    "water-spout", "astral-barrage", "make-it-rain", "breaking-swipe",
    "icy-wind", "electroweb", "bulldoze", "snarl", "brutal-swing"
}


async def build_pokemon(
    session, 
    pokemon_input: PokemonSetInput
) -> tuple[Pokemon, PokemonModel | None]:
    """Build Pokemon dataclass from input with Pokedex lookup."""
    db_pokemon = await lookup_pokemon(session, pokemon_input.species)
    
    if not db_pokemon:
        raise HTTPException(
            status_code=400,
            detail=f"Pokemon '{pokemon_input.species}' not found in Pokedex"
        )
    
    # Get base stats
    base_stats = {
        "hp": db_pokemon.hp,
        "atk": db_pokemon.attack,
        "def": db_pokemon.defense,
        "spa": db_pokemon.special_attack,
        "spd": db_pokemon.special_defense,
        "spe": db_pokemon.speed,
    }
    
    # Calculate final stats
    final_stats = calculate_all_stats(
        base_stats=base_stats,
        evs=pokemon_input.evs,
        ivs=pokemon_input.ivs,
        level=pokemon_input.level,
        nature=pokemon_input.nature
    )
    
    # Get types
    types = [t.name for t in db_pokemon.types] if db_pokemon.types else ["normal"]
    
    # Build Pokemon dataclass
    pokemon = Pokemon(
        species=db_pokemon.name,
        level=pokemon_input.level,
        hp=final_stats["hp"],
        attack=final_stats["atk"],
        defense=final_stats["def"],
        sp_attack=final_stats["spa"],
        sp_defense=final_stats["spd"],
        speed=final_stats["spe"],
        current_hp_percent=pokemon_input.current_hp_percent,
        types=types,
        tera_type=pokemon_input.tera_type,
        is_terastallized=pokemon_input.is_terastallized,
        ability=pokemon_input.ability,
        item=pokemon_input.item,
        status=pokemon_input.status,
        atk_boost=pokemon_input.stat_boosts.get("atk", 0),
        def_boost=pokemon_input.stat_boosts.get("def", 0),
        spa_boost=pokemon_input.stat_boosts.get("spa", 0),
        spd_boost=pokemon_input.stat_boosts.get("spd", 0),
        spe_boost=pokemon_input.stat_boosts.get("spe", 0),
    )
    
    return pokemon, db_pokemon


async def build_move(session, move_name: str) -> Move:
    """Build Move dataclass from name with Pokedex lookup."""
    db_move = await lookup_move(session, move_name)
    
    if not db_move:
        raise HTTPException(
            status_code=400,
            detail=f"Move '{move_name}' not found in Pokedex"
        )
    
    move_type = db_move.type.name if db_move.type else "normal"
    is_spread = db_move.name in SPREAD_MOVES
    
    return Move(
        name=db_move.name,
        power=db_move.power or 0,
        type=move_type,
        category=db_move.damage_class,
        is_spread=is_spread,
    )


def build_field(field_input: FieldInput | None) -> Field:
    """Build Field dataclass from input."""
    if not field_input:
        return Field(is_doubles=True)
    
    abilities = [a.lower() for a in field_input.active_abilities]
    
    return Field(
        weather=field_input.weather,
        terrain=field_input.terrain,
        has_reflect="reflect" in field_input.screens,
        has_light_screen="light-screen" in field_input.screens,
        has_aurora_veil="aurora-veil" in field_input.screens,
        has_helping_hand=field_input.has_helping_hand,
        has_friend_guard=field_input.has_friend_guard,
        has_tablets_of_ruin="tablets-of-ruin" in abilities,
        has_sword_of_ruin="sword-of-ruin" in abilities,
        has_vessel_of_ruin="vessel-of-ruin" in abilities,
        has_beads_of_ruin="beads-of-ruin" in abilities,
        is_doubles=field_input.is_doubles,
    )


# =============================================================================
# ENDPOINTS
# =============================================================================

@router.post("/calculate", response_model=DamageResponse)
async def calculate_damage(
    request: DamageRequest,
    session: DBSession,
    user: CurrentUser,
) -> DamageResponse:
    """
    Calculate VGC damage matrix for attacker/defender pairs.
    
    Automatically looks up Pokemon and Move data from the Pokedex.
    Calculates final stats from base stats + EVs + IVs + Nature.
    
    Returns damage results for all move combinations between attackers and defenders.
    """
    if not request.attackers:
        raise HTTPException(status_code=400, detail="At least one attacker required")
    if not request.defenders:
        raise HTTPException(status_code=400, detail="At least one defender required")
    
    calc = DamageCalculator()
    field = build_field(request.field)
    
    matchups = []
    
    # Calculate damage for each attacker/defender pair
    for atk_input in request.attackers:
        attacker, db_atk = await build_pokemon(session, atk_input)
        
        # Get moves for this attacker
        moves_to_calc = atk_input.moves if atk_input.moves else []
        if not moves_to_calc:
            # If no moves specified, skip this matchup
            continue
        
        for def_input in request.defenders:
            defender, db_def = await build_pokemon(session, def_input)
            
            move_results = []
            
            for move_name in moves_to_calc:
                try:
                    move = await build_move(session, move_name)
                except HTTPException:
                    # Skip moves not found
                    continue
                
                # Skip status moves
                if move.category == "status":
                    continue
                
                # Calculate damage
                result = calc.calculate(attacker, defender, move, field)
                
                # Calculate KO chances
                defender_max_hp = defender.hp
                current_hp = int(defender_max_hp * def_input.current_hp_percent / 100)
                
                ohko = sum(1 for r in result.rolls if r >= current_hp) / 16
                twohko = sum(1 for r in result.rolls if r * 2 >= current_hp) / 16
                
                min_pct = (result.min_damage / defender_max_hp) * 100
                max_pct = (result.max_damage / defender_max_hp) * 100
                
                # Build summary
                summary = f"{result.min_damage}-{result.max_damage} ({min_pct:.1f}%-{max_pct:.1f}%)"
                if ohko >= 1.0:
                    summary += " guaranteed OHKO"
                elif ohko > 0:
                    summary += f" {ohko*100:.0f}% chance to OHKO"
                
                move_results.append(MoveDamageResult(
                    move_name=move.name,
                    move_type=move.type,
                    category=move.category,
                    is_spread=move.is_spread,
                    min_damage=result.min_damage,
                    max_damage=result.max_damage,
                    min_percent=round(min_pct, 1),
                    max_percent=round(max_pct, 1),
                    ohko_chance=round(ohko, 2),
                    twohko_chance=round(twohko, 2),
                    rolls=result.rolls,
                    summary=summary,
                ))
            
            if move_results:
                matchups.append(MatchupResult(
                    attacker=attacker.species,
                    attacker_item=attacker.item,
                    defender=defender.species,
                    defender_hp=defender.hp,
                    moves=move_results,
                ))
    
    return DamageResponse(matchups=matchups)
