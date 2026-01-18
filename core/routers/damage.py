"""
Damage Calculator API Router

Provides REST API endpoints for damage calculations.
"""
from typing import Annotated
from fastapi import APIRouter, Query, HTTPException
from pydantic import BaseModel

from core.services.damage_calculator import (
    DamageCalculator,
    Pokemon,
    Move,
    Field,
)
from core.utils.dependencies import CurrentUser, DBSession


router = APIRouter(prefix="/api/damage", tags=["damage"])


# =============================================================================
# SCHEMAS
# =============================================================================

class PokemonInput(BaseModel):
    """Pokemon input for damage calculation."""
    species: str
    level: int = 50
    hp: int = 100
    attack: int = 100
    defense: int = 100
    sp_attack: int = 100
    sp_defense: int = 100
    speed: int = 100
    types: list[str] = ["normal"]
    tera_type: str | None = None
    is_terastallized: bool = False
    ability: str | None = None
    item: str | None = None
    status: str | None = None
    atk_boost: int = 0
    def_boost: int = 0
    spa_boost: int = 0
    spd_boost: int = 0


class MoveInput(BaseModel):
    """Move input for damage calculation."""
    name: str
    power: int
    type: str
    category: str  # physical, special, status
    is_spread: bool = False
    is_critical: bool = False


class FieldInput(BaseModel):
    """Field conditions input."""
    weather: str | None = None
    terrain: str | None = None
    has_reflect: bool = False
    has_light_screen: bool = False
    has_aurora_veil: bool = False
    has_helping_hand: bool = False
    has_friend_guard: bool = False
    # Treasures of Ruin abilities (active on field)
    has_tablets_of_ruin: bool = False   # Reduces Atk
    has_sword_of_ruin: bool = False     # Reduces Def
    has_vessel_of_ruin: bool = False    # Reduces SpA
    has_beads_of_ruin: bool = False     # Reduces SpD
    is_doubles: bool = True


class DamageRequest(BaseModel):
    """Request body for damage calculation."""
    attacker: PokemonInput
    defender: PokemonInput
    move: MoveInput
    field: FieldInput | None = None


class DamageResponse(BaseModel):
    """Response for damage calculation."""
    min_damage: int
    max_damage: int
    min_percent: float
    max_percent: float
    rolls: list[int]
    ohko_chance: float
    twohko_chance: float
    summary: str


# =============================================================================
# ENDPOINTS
# =============================================================================

@router.post("/calculate", response_model=DamageResponse)
async def calculate_damage(
    request: DamageRequest,
    user: CurrentUser,
) -> DamageResponse:
    """
    Calculate damage for a move.
    
    Provides accurate Gen 9 damage calculations including:
    - Type effectiveness
    - STAB and Tera type bonuses
    - Weather and terrain modifiers
    - Ability and item effects
    - Screen reductions
    - Doubles spread damage reduction
    
    Returns all 16 possible damage rolls with KO chances.
    """
    calc = DamageCalculator()
    
    # Convert inputs to dataclasses
    attacker = Pokemon(
        species=request.attacker.species,
        level=request.attacker.level,
        hp=request.attacker.hp,
        attack=request.attacker.attack,
        defense=request.attacker.defense,
        sp_attack=request.attacker.sp_attack,
        sp_defense=request.attacker.sp_defense,
        speed=request.attacker.speed,
        types=request.attacker.types,
        tera_type=request.attacker.tera_type,
        is_terastallized=request.attacker.is_terastallized,
        ability=request.attacker.ability,
        item=request.attacker.item,
        status=request.attacker.status,
        atk_boost=request.attacker.atk_boost,
        def_boost=request.attacker.def_boost,
        spa_boost=request.attacker.spa_boost,
        spd_boost=request.attacker.spd_boost,
    )
    
    defender = Pokemon(
        species=request.defender.species,
        level=request.defender.level,
        hp=request.defender.hp,
        attack=request.defender.attack,
        defense=request.defender.defense,
        sp_attack=request.defender.sp_attack,
        sp_defense=request.defender.sp_defense,
        speed=request.defender.speed,
        types=request.defender.types,
        tera_type=request.defender.tera_type,
        is_terastallized=request.defender.is_terastallized,
        ability=request.defender.ability,
        item=request.defender.item,
        status=request.defender.status,
    )
    
    move = Move(
        name=request.move.name,
        power=request.move.power,
        type=request.move.type,
        category=request.move.category,
        is_spread=request.move.is_spread,
        is_critical=request.move.is_critical,
    )
    
    field_data = request.field or FieldInput()
    field = Field(
        weather=field_data.weather,
        terrain=field_data.terrain,
        has_reflect=field_data.has_reflect,
        has_light_screen=field_data.has_light_screen,
        has_aurora_veil=field_data.has_aurora_veil,
        has_helping_hand=field_data.has_helping_hand,
        has_friend_guard=field_data.has_friend_guard,
        has_tablets_of_ruin=field_data.has_tablets_of_ruin,
        has_sword_of_ruin=field_data.has_sword_of_ruin,
        has_vessel_of_ruin=field_data.has_vessel_of_ruin,
        has_beads_of_ruin=field_data.has_beads_of_ruin,
        is_doubles=field_data.is_doubles,
    )
    
    result = calc.calculate(attacker, defender, move, field)
    
    return DamageResponse(
        min_damage=result.min_damage,
        max_damage=result.max_damage,
        min_percent=round(result.min_percent, 1),
        max_percent=round(result.max_percent, 1),
        rolls=result.rolls,
        ohko_chance=round(result.ohko_chance, 3),
        twohko_chance=round(result.twohko_chance, 3),
        summary=result.summary,
    )


@router.get("/quick")
async def quick_damage(
    attacker: str,
    defender: str,
    move_name: str,
    move_power: int,
    move_type: str,
    move_category: str,
    user: CurrentUser,
    attacker_attack: int = 100,
    defender_defense: int = 100,
    attacker_types: str = "normal",
    defender_types: str = "normal",
    attacker_item: str | None = None,
    attacker_ability: str | None = None,
    attacker_tera: str | None = None,
    weather: str | None = None,
    terrain: str | None = None,
) -> dict:
    """
    Quick damage calculation with minimal inputs.
    
    For simple calculations without full Pokemon data.
    """
    calc = DamageCalculator()
    
    attacker_pokemon = Pokemon(
        species=attacker,
        attack=attacker_attack if move_category == "physical" else 100,
        sp_attack=attacker_attack if move_category == "special" else 100,
        types=attacker_types.split(","),
        item=attacker_item,
        ability=attacker_ability,
        tera_type=attacker_tera,
        is_terastallized=bool(attacker_tera),
    )
    
    defender_pokemon = Pokemon(
        species=defender,
        defense=defender_defense if move_category == "physical" else 100,
        sp_defense=defender_defense if move_category == "special" else 100,
        types=defender_types.split(","),
    )
    
    move = Move(
        name=move_name,
        power=move_power,
        type=move_type,
        category=move_category,
    )
    
    field = Field(weather=weather, terrain=terrain)
    
    result = calc.calculate(attacker_pokemon, defender_pokemon, move, field)
    
    return {
        "summary": result.summary,
        "min_damage": result.min_damage,
        "max_damage": result.max_damage,
        "ohko_chance": result.ohko_chance,
    }
