"""
Benchmark Team models - Competitive VGC teams from tournaments.

Refactored with normalized slots for proper Pokemon data structure.
"""
from datetime import datetime, date
from typing import Any, Optional, List, TYPE_CHECKING
from uuid import uuid4, UUID

from sqlalchemy import Column, Text, Index, String
from sqlalchemy.dialects.postgresql import JSONB
from sqlmodel import SQLModel, Field, Relationship

if TYPE_CHECKING:
    from core.models.pokedex import Pokemon, Item, Ability, Type, Move


class BenchmarkTeamSlot(SQLModel, table=True):
    """
    Normalized slot for a single Pokemon in a benchmark team.
    
    Same structure as TeamSlot but for benchmark teams.
    References Pokedex tables for proper analytics.
    """
    __tablename__ = "benchmark_team_slots"

    id: UUID = Field(default_factory=uuid4, primary_key=True)
    benchmark_team_id: UUID = Field(foreign_key="benchmark_teams.id", index=True)
    slot_index: int = Field(ge=1, le=6)
    
    # Relations to Knowledge Base (Pokedex)
    pokemon_id: int = Field(foreign_key="pokemon.id", index=True)
    item_id: Optional[int] = Field(default=None, foreign_key="items.id", index=True)
    ability_id: Optional[int] = Field(default=None, foreign_key="abilities.id")
    tera_type_id: Optional[int] = Field(default=None, foreign_key="types.id")
    
    # Moves (denormalized for simpler querying)
    move1_id: Optional[int] = Field(default=None, foreign_key="moves.id")
    move2_id: Optional[int] = Field(default=None, foreign_key="moves.id")
    move3_id: Optional[int] = Field(default=None, foreign_key="moves.id")
    move4_id: Optional[int] = Field(default=None, foreign_key="moves.id")

    # Stats configuration
    nature: Optional[str] = Field(default=None, max_length=20)
    evs: dict[str, int] = Field(default={}, sa_column=Column(JSONB))  # {"hp": 4, "atk": 252}
    ivs: dict[str, int] = Field(default={}, sa_column=Column(JSONB))  # {"atk": 0}
    
    # Metadata
    shiny: bool = Field(default=False)
    gender: Optional[str] = Field(default=None, max_length=10)
    level: int = Field(default=50)
    nickname: Optional[str] = Field(default=None, max_length=50)
    
    # Relationship back to team
    team: "BenchmarkTeam" = Relationship(back_populates="slots")
    
    # Relationships to Pokedex Models
    pokemon: Optional["Pokemon"] = Relationship(
        sa_relationship_kwargs={"foreign_keys": "[BenchmarkTeamSlot.pokemon_id]"}
    )
    item: Optional["Item"] = Relationship(
        sa_relationship_kwargs={"foreign_keys": "[BenchmarkTeamSlot.item_id]"}
    )
    ability: Optional["Ability"] = Relationship(
        sa_relationship_kwargs={"foreign_keys": "[BenchmarkTeamSlot.ability_id]"}
    )
    tera_type: Optional["Type"] = Relationship(
        sa_relationship_kwargs={"foreign_keys": "[BenchmarkTeamSlot.tera_type_id]"}
    )
    move1: Optional["Move"] = Relationship(
        sa_relationship_kwargs={"foreign_keys": "[BenchmarkTeamSlot.move1_id]"}
    )
    move2: Optional["Move"] = Relationship(
        sa_relationship_kwargs={"foreign_keys": "[BenchmarkTeamSlot.move2_id]"}
    )
    move3: Optional["Move"] = Relationship(
        sa_relationship_kwargs={"foreign_keys": "[BenchmarkTeamSlot.move3_id]"}
    )
    move4: Optional["Move"] = Relationship(
        sa_relationship_kwargs={"foreign_keys": "[BenchmarkTeamSlot.move4_id]"}
    )


class BenchmarkTeam(SQLModel, table=True):
    """
    A competitive VGC team from tournaments/events.
    
    Sourced from VGCPastes Repository and similar sources.
    Pokemon data is stored in BenchmarkTeamSlot for proper normalization.
    """
    __tablename__ = "benchmark_teams"
    
    id: UUID = Field(default_factory=uuid4, primary_key=True)
    
    # Source info (kept for traceability)
    source_name: str = Field(max_length=100, default="vgcpastes")
    
    # Regulation and format
    regulation: str = Field(max_length=10, index=True)  # "I", "J", "H", etc.
    format: str = Field(max_length=50, default="gen9vgc2025")
    
    # Team metadata
    description: str = Field(sa_column=Column(Text))
    author_name: str = Field(max_length=200)
    pokepaste_url: str | None = Field(default=None, sa_column=Column(Text))
    
    # Event info
    tournament: str | None = Field(default=None, max_length=200)
    placement: str | None = Field(default=None, max_length=50)
    date_shared: date | None = Field(default=None, index=True)
    
    # Parsing status
    has_ev_spreads: bool = Field(default=False)
    is_parsed: bool = Field(default=False)  # True if slots are populated
    
    # Relational Slots (normalized Pokemon data)
    slots: List[BenchmarkTeamSlot] = Relationship(
        back_populates="team",
        sa_relationship_kwargs={"cascade": "all, delete-orphan"}
    )
    
    # Timestamps
    created_at: datetime = Field(default_factory=datetime.utcnow)
    updated_at: datetime = Field(default_factory=datetime.utcnow)
    
    # Indexes
    __table_args__ = (
        Index("ix_benchmark_teams_regulation_date", "regulation", "date_shared"),
    )
