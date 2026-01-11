"""
Pokedex Service.

Provides optimized data access for AI agents to retrieve Pokémon context.
"""
from typing import Optional, List
from sqlalchemy import select
from sqlalchemy.orm import selectinload

from core.utils.dependencies import DBSession
from core.models.pokedex import Pokemon, Move, Ability, Type, Item

class PokedexService:
    @staticmethod
    async def get_pokemon_list(
        session: DBSession, 
        skip: int = 0, 
        limit: int = 20, 
        search: Optional[str] = None
    ) -> List[Pokemon]:
        """List Pokémon with optional search on name."""
        stmt = select(Pokemon).options(
            selectinload(Pokemon.types),
            selectinload(Pokemon.abilities)
        ).offset(skip).limit(limit).order_by(Pokemon.id)
        
        if search:
            stmt = stmt.where(Pokemon.name.ilike(f"%{search}%"))
            
        result = await session.execute(stmt)
        return result.scalars().all()

    @staticmethod
    async def get_items_list(
        session: DBSession,
        skip: int = 0,
        limit: int = 50,
        category: Optional[str] = None,
        search: Optional[str] = None
    ) -> List[Item]:
        """List items with optional filtering."""
        stmt = select(Item).offset(skip).limit(limit).order_by(Item.name)
        
        if category:
            stmt = stmt.where(Item.category == category)
        
        if search:
            stmt = stmt.where(Item.name.ilike(f"%{search}%"))
            
        result = await session.execute(stmt)
        return result.scalars().all()

    @staticmethod
    async def get_moves_list(
        session: DBSession,
        skip: int = 0,
        limit: int = 50,
        type_name: Optional[str] = None,
        damage_class: Optional[str] = None,
        search: Optional[str] = None,
        pokemon_name: Optional[str] = None
    ) -> List[Move]:
        """List moves with optional filtering, including by Pokemon learnset."""
        from core.models.pokedex import PokemonMoveLink
        
        stmt = select(Move).options(
            selectinload(Move.type)
        ).order_by(Move.name)
        
        # Filter by Pokemon learnset
        if pokemon_name:
            norm_name = pokemon_name.lower().replace(" ", "-").replace(".", "").replace("'", "")
            stmt = stmt.join(PokemonMoveLink, Move.id == PokemonMoveLink.move_id).join(
                Pokemon, PokemonMoveLink.pokemon_id == Pokemon.id
            ).where(Pokemon.name.ilike(f"{norm_name}%"))
        
        if type_name:
            stmt = stmt.join(Move.type).where(Type.name == type_name.lower())
        
        if damage_class:
            stmt = stmt.where(Move.damage_class == damage_class.lower())
        
        if search:
            stmt = stmt.where(Move.name.ilike(f"%{search}%"))
        
        stmt = stmt.offset(skip).limit(limit)
            
        result = await session.execute(stmt)
        return result.scalars().all()

    @staticmethod
    async def get_pokemon_context(name: str, session: DBSession) -> dict | None:
        """
        Retrieve enriched Pokémon data formatted for AI context.
        Includes: Stats, Abilities, Types, and signature/important moves.
        """
        stmt = (
            select(Pokemon)
            .where(Pokemon.name == name.lower())
            .options(
                selectinload(Pokemon.types),
                selectinload(Pokemon.abilities),
                selectinload(Pokemon.moves) # Warning: This might be large if we loaded all moves
            )
        )
        result = await session.execute(stmt)
        pkmn = result.scalar_one_or_none()
        
        if not pkmn:
            return None
            
        # Format for AI
        return {
            "name": pkmn.name,
            "types": [t.name for t in pkmn.types],
            "stats": {
                "hp": pkmn.hp,
                "atk": pkmn.attack,
                "def": pkmn.defense,
                "spa": pkmn.special_attack,
                "spd": pkmn.special_defense,
                "spe": pkmn.speed
            },
            "abilities": [
                {
                    "name": a.name, 
                    "effect": a.short_effect or a.effect
                } 
                for a in pkmn.abilities
            ],
            "sprites": {
                "front": pkmn.sprite_official or pkmn.sprite_front_default
            },
            # TODO: Filter for relevant moves (STAB, high power, status)
            "move_count": len(pkmn.moves)
        }

    @staticmethod
    async def get_move_context(name: str, session: DBSession) -> dict | None:
        """Retrieve move details for AI."""
        stmt = (
            select(Move)
            .where(Move.name == name.lower())
            .options(selectinload(Move.type))
        )
        result = await session.execute(stmt)
        move = result.scalar_one_or_none()
        
        if not move:
            return None
            
        return {
            "name": move.name,
            "type": move.type.name if move.type else "unknown",
            "category": move.damage_class,
            "power": move.power,
            "accuracy": move.accuracy,
            "pp": move.pp,
            "effect": move.flavor_text,
            "priority": move.priority
        }
