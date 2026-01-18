"""
Damage Calculator AI Tool

Provides damage calculation capabilities for the AI agent.
"""
from typing import Any

from core.services.damage_calculator import (
    DamageCalculator,
    Pokemon,
    Move,
    Field,
    DamageResult,
)
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import select

from core.models.pokedex import Pokemon as PokemonModel, Move as MoveModel


async def lookup_pokemon_stats(
    session: AsyncSession,
    species: str,
) -> dict | None:
    """Look up Pokemon base stats from Pokedex."""
    # Normalize name
    name = species.lower().replace(" ", "-")
    
    result = await session.execute(
        select(PokemonModel).where(PokemonModel.name == name)
    )
    pokemon = result.scalar_one_or_none()
    
    if not pokemon:
        return None
    
    return {
        "species": pokemon.name,
        "hp": pokemon.hp,
        "attack": pokemon.attack,
        "defense": pokemon.defense,
        "sp_attack": pokemon.special_attack,
        "sp_defense": pokemon.special_defense,
        "speed": pokemon.speed,
    }


async def lookup_move(
    session: AsyncSession,
    move_name: str,
) -> dict | None:
    """Look up move data from Pokedex."""
    name = move_name.lower().replace(" ", "-")
    
    result = await session.execute(
        select(MoveModel).where(MoveModel.name == name)
    )
    move = result.scalar_one_or_none()
    
    if not move:
        return None
    
    return {
        "name": move.name,
        "power": move.power or 0,
        "type": move.type.name if move.type else "normal",
        "category": move.damage_class,
    }


async def calculate_damage_tool(
    session: AsyncSession,
    attacker_species: str,
    defender_species: str,
    move_name: str,
    attacker_item: str | None = None,
    defender_item: str | None = None,
    attacker_ability: str | None = None,
    defender_ability: str | None = None,
    attacker_tera_type: str | None = None,
    weather: str | None = None,
    terrain: str | None = None,
    is_doubles: bool = True,
    is_spread: bool = False,
) -> dict[str, Any]:
    """
    Calculate damage for a move in VGC.
    
    This tool calculates the damage range and KO chances for a Pokemon
    using a specific move against another Pokemon.
    
    Args:
        attacker_species: Attacking Pokemon species (e.g., "Ogerpon-Hearthflame")
        defender_species: Defending Pokemon species (e.g., "Urshifu")
        move_name: Name of the move (e.g., "Ivy Cudgel")
        attacker_item: Attacker's held item (optional)
        defender_item: Defender's held item (optional)
        attacker_ability: Attacker's ability (optional)
        defender_ability: Defender's ability (optional)
        attacker_tera_type: Attacker's Tera type if Terastallized (optional)
        weather: Current weather (sun, rain, sand, snow)
        terrain: Current terrain (electric, grassy, psychic, misty)
        is_doubles: Whether in doubles format (default True for VGC)
        is_spread: Whether the move hits multiple targets
    
    Returns:
        Dictionary with damage results including:
        - min_damage: Minimum possible damage
        - max_damage: Maximum possible damage
        - min_percent: Minimum damage as HP percentage
        - max_percent: Maximum damage as HP percentage
        - ohko_chance: Probability of one-hit KO
        - summary: Human-readable summary
    """
    # Lookup attacker
    attacker_stats = await lookup_pokemon_stats(session, attacker_species)
    if not attacker_stats:
        return {"error": f"Pokemon not found: {attacker_species}"}
    
    # Lookup defender
    defender_stats = await lookup_pokemon_stats(session, defender_species)
    if not defender_stats:
        return {"error": f"Pokemon not found: {defender_species}"}
    
    # Lookup move
    move_data = await lookup_move(session, move_name)
    if not move_data:
        return {"error": f"Move not found: {move_name}"}
    
    # Build attacker Pokemon
    attacker = Pokemon(
        species=attacker_stats["species"],
        hp=attacker_stats["hp"],
        attack=attacker_stats["attack"],
        defense=attacker_stats["defense"],
        sp_attack=attacker_stats["sp_attack"],
        sp_defense=attacker_stats["sp_defense"],
        speed=attacker_stats["speed"],
        types=["normal"],  # Would need type lookup
        item=attacker_item,
        ability=attacker_ability,
        tera_type=attacker_tera_type,
        is_terastallized=bool(attacker_tera_type),
    )
    
    # Build defender Pokemon
    defender = Pokemon(
        species=defender_stats["species"],
        hp=defender_stats["hp"],
        attack=defender_stats["attack"],
        defense=defender_stats["defense"],
        sp_attack=defender_stats["sp_attack"],
        sp_defense=defender_stats["sp_defense"],
        speed=defender_stats["speed"],
        types=["normal"],  # Would need type lookup
        item=defender_item,
        ability=defender_ability,
    )
    
    # Build move
    move = Move(
        name=move_data["name"],
        power=move_data["power"],
        type=move_data["type"],
        category=move_data["category"],
        is_spread=is_spread,
    )
    
    # Build field
    field = Field(
        weather=weather,
        terrain=terrain,
        is_doubles=is_doubles,
    )
    
    # Calculate damage
    calc = DamageCalculator()
    result = calc.calculate(attacker, defender, move, field)
    
    return {
        "attacker": attacker_species,
        "defender": defender_species,
        "move": move_name,
        "min_damage": result.min_damage,
        "max_damage": result.max_damage,
        "min_percent": round(result.min_percent, 1),
        "max_percent": round(result.max_percent, 1),
        "ohko_chance": round(result.ohko_chance * 100, 1),
        "rolls": result.rolls,
        "summary": result.summary,
    }


# Tool definition for AI agent registration
DAMAGE_CALCULATOR_TOOL = {
    "name": "calculate_damage",
    "description": """Calculate VGC damage for a Pokemon move.
    
Returns the damage range (min-max), damage percentages, and OHKO probability.
Accounts for items, abilities, Tera types, weather, and terrain.

Example: calculate_damage("Ogerpon-Hearthflame", "Urshifu", "Ivy Cudgel", 
                          attacker_tera_type="fire", weather="sun")
""",
    "function": calculate_damage_tool,
    "parameters": {
        "attacker_species": "string - Attacking Pokemon",
        "defender_species": "string - Defending Pokemon", 
        "move_name": "string - Move being used",
        "attacker_item": "string (optional) - Attacker's item",
        "attacker_ability": "string (optional) - Attacker's ability",
        "attacker_tera_type": "string (optional) - Tera type if active",
        "weather": "string (optional) - sun/rain/sand/snow",
        "terrain": "string (optional) - electric/grassy/psychic/misty",
    }
}
