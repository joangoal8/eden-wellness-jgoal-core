"""
Pokedex Models - Native Pokémon Access.
"""
from typing import Optional, List
from uuid import UUID, uuid4
from sqlalchemy import Column, Integer, String, Boolean, ForeignKey, JSON
from sqlalchemy.dialects.postgresql import JSONB
from sqlmodel import Field, Relationship, SQLModel

# ============================================================================
# ASSOCIATION TABLES
# ============================================================================

class PokemonTypeLink(SQLModel, table=True):
    pokemon_id: int = Field(foreign_key="pokemon.id", primary_key=True)
    type_id: int = Field(foreign_key="types.id", primary_key=True)
    slot: int  # 1 or 2

class PokemonAbilityLink(SQLModel, table=True):
    pokemon_id: int = Field(foreign_key="pokemon.id", primary_key=True)
    ability_id: int = Field(foreign_key="abilities.id", primary_key=True)
    is_hidden: bool = False
    slot: int

class PokemonMoveLink(SQLModel, table=True):
    pokemon_id: int = Field(foreign_key="pokemon.id", primary_key=True)
    move_id: int = Field(foreign_key="moves.id", primary_key=True)
    learn_method: str  # level-up, machine, egg, tutor


# ============================================================================
# CORE MODELS
# ============================================================================

class Type(SQLModel, table=True):
    __tablename__ = "types"
    id: int = Field(primary_key=True, description="PokeAPI ID")
    name: str = Field(index=True, unique=True)
    
    # Relationships
    pokemon: List["Pokemon"] = Relationship(back_populates="types", link_model=PokemonTypeLink)
    moves: List["Move"] = Relationship(back_populates="type")


class Ability(SQLModel, table=True):
    __tablename__ = "abilities"
    id: int = Field(primary_key=True, description="PokeAPI ID")
    name: str = Field(index=True, unique=True)
    effect: str = Field(sa_column=Column(String))
    short_effect: str = Field(sa_column=Column(String))
    
    # Relationships
    pokemon: List["Pokemon"] = Relationship(back_populates="abilities", link_model=PokemonAbilityLink)


class Move(SQLModel, table=True):
    __tablename__ = "moves"
    id: int = Field(primary_key=True, description="PokeAPI ID")
    name: str = Field(index=True, unique=True)
    accuracy: Optional[int] = None
    effect_chance: Optional[int] = None
    pp: int
    priority: int = 0
    power: Optional[int] = None
    damage_class: str # physical, special, status
    
    effect_entries: Optional[List[dict]] = Field(default=None, sa_column=Column(JSONB))
    stat_changes: Optional[List[dict]] = Field(default=None, sa_column=Column(JSONB))
    flavor_text: Optional[str] = None
    
    type_id: int = Field(foreign_key="types.id")
    
    # Relationships
    type: Optional[Type] = Relationship(back_populates="moves")
    pokemon: List["Pokemon"] = Relationship(back_populates="moves", link_model=PokemonMoveLink)


class Item(SQLModel, table=True):
    __tablename__ = "items"
    id: int = Field(primary_key=True, description="PokeAPI ID")
    name: str = Field(index=True, unique=True)
    effect: str
    short_effect: Optional[str] = None
    category: str = Field(index=True) # e.g. held-items, medicine
    cost: int = 0
    fling_power: Optional[int] = None
    sprite_url: Optional[str] = None


class Pokemon(SQLModel, table=True):
    __tablename__ = "pokemon"
    id: int = Field(primary_key=True, description="PokeAPI ID")
    name: str = Field(index=True, unique=True)
    base_experience: Optional[int] = None
    height: int
    weight: int
    order: int
    
    # Stats (stored as flat columns for easier querying/analytics)
    hp: int
    attack: int
    defense: int
    special_attack: int
    special_defense: int
    speed: int
    
    # Sprites (Prioritized: official -> dream -> default)
    sprite_front_default: Optional[str] = None
    sprite_official: Optional[str] = None
    sprite_icon: Optional[str] = None
    
    # Relationships
    types: List[Type] = Relationship(back_populates="pokemon", link_model=PokemonTypeLink)
    abilities: List[Ability] = Relationship(back_populates="pokemon", link_model=PokemonAbilityLink)
    moves: List[Move] = Relationship(back_populates="pokemon", link_model=PokemonMoveLink)
