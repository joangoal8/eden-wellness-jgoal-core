"""Team schemas for validation and API responses."""
from typing import Literal
from uuid import UUID
from datetime import datetime
from pydantic import BaseModel, Field, conlist, validator

class Stats(BaseModel):
    """Pokemon stats (IVs/EVs)."""
    hp: int = 0
    atk: int = 0
    def_: int = Field(0, alias="def")
    spa: int = 0
    spd: int = 0
    spe: int = 0
    
    class Config:
        populate_by_name = True

class PokemonSet(BaseModel):
    """Detailed Pokemon set validation schema."""
    species: str
    nickname: str | None = None
    gender: Literal["M", "F", "N"] | None = None
    level: int = Field(50, ge=1, le=100)
    shiny: bool = False
    
    item: str | None = None
    ability: str | None = None
    tera_type: str | None = None
    nature: str | None = None
    
    moves: list[str] = Field(default_factory=list, max_items=4)
    
    evs: Stats = Field(default_factory=Stats)
    ivs: Stats = Field(default_factory=lambda: Stats(hp=31, atk=31, def_=31, spa=31, spd=31, spe=31))

class TeamCreate(BaseModel):
    """Schema for creating a new team."""
    name: str
    format: str
    public: bool = False
    slots: list[PokemonSet] = Field(..., max_items=6)
    tags: list[str] = []
    notes: str | None = None  # Strategy notes, damage calcs, matchup plans

class TeamImportRequest(BaseModel):
    """Schema for importing a team from text or URL."""
    text: str | None = None
    url: str | None = None
    name: str | None = None
    format: str = "gen9vgc2026regf"

from core.schemas.pokedex import PokemonRead, ItemRead, AbilityRead, MoveRead, TypeRead

# ... (Previous code)

class TeamSlotRead(PokemonSet):
    """Enriched team slot with full Pokedex data."""
    pokemon_data: PokemonRead | None = None
    item_data: ItemRead | None = None
    ability_data: AbilityRead | None = None
    tera_type_data: TypeRead | None = None
    moves_data: list[MoveRead] = []

    class Config:
        from_attributes = True

class TeamResponse(BaseModel):
    """Schema for team response."""
    id: UUID
    user_id: str
    name: str
    format: str
    public: bool = False
    slots: list[TeamSlotRead]
    tags: list[str]
    notes: str | None = None
    created_at: datetime
    updated_at: datetime

    class Config:
        from_attributes = True
