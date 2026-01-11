"""Team model for saved team compositions."""
from datetime import datetime
from typing import Any, Optional, List
from uuid import UUID, uuid4

from sqlmodel import Column, Field, SQLModel, Relationship
from sqlalchemy.dialects.postgresql import JSONB, ARRAY
from sqlalchemy import String




# Forward references for Pokedex relations if needed, but for now we use ID FKs
# We can use Relationship to load details

class TeamSlot(SQLModel, table=True):
    """Normalized slot for a single Pokemon in a team."""
    __tablename__ = "team_slots"

    id: UUID = Field(default_factory=uuid4, primary_key=True)
    team_id: UUID = Field(foreign_key="teams.id", index=True)
    slot_index: int = Field(ge=1, le=6)
    
    # Relations to Knowledge Base
    # Storing IDs allows for powerful analytics queries
    pokemon_id: int = Field(foreign_key="pokemon.id", index=True)
    item_id: Optional[int] = Field(default=None, foreign_key="items.id", index=True)
    ability_id: Optional[int] = Field(default=None, foreign_key="abilities.id")
    tera_type_id: Optional[int] = Field(default=None, foreign_key="types.id")
    
    # Moves (Denormalized columns for simplified querying of 'move usage')
    move1_id: Optional[int] = Field(default=None, foreign_key="moves.id")
    move2_id: Optional[int] = Field(default=None, foreign_key="moves.id")
    move3_id: Optional[int] = Field(default=None, foreign_key="moves.id")
    move4_id: Optional[int] = Field(default=None, foreign_key="moves.id")

    # Stats configuration
    nature: Optional[str] = Field(default=None)
    evs: dict[str, int] = Field(default={}, sa_column=Column(JSONB)) # {hp: 4, atk: 252...}
    ivs: dict[str, int] = Field(default={}, sa_column=Column(JSONB)) # {atk: 0...}
    
    # Metadata
    shiny: bool = Field(default=False)
    gender: Optional[str] = Field(default=None)
    level: int = Field(default=50)
    
    team: "Team" = Relationship(back_populates="slots")
    
    # Relationships to Pokedex Models
    pokemon: Optional["Pokemon"] = Relationship()
    item: Optional["Item"] = Relationship()
    ability: Optional["Ability"] = Relationship()
    tera_type: Optional["Type"] = Relationship()
    move1: Optional["Move"] = Relationship(sa_relationship_kwargs={"foreign_keys": "TeamSlot.move1_id"})
    move2: Optional["Move"] = Relationship(sa_relationship_kwargs={"foreign_keys": "TeamSlot.move2_id"})
    move3: Optional["Move"] = Relationship(sa_relationship_kwargs={"foreign_keys": "TeamSlot.move3_id"})
    move4: Optional["Move"] = Relationship(sa_relationship_kwargs={"foreign_keys": "TeamSlot.move4_id"})


class Team(SQLModel, table=True):
    """Saved team composition."""
    
    __tablename__ = "teams"
    
    id: UUID = Field(default_factory=uuid4, primary_key=True)
    user_id: str = Field(max_length=128, index=True)  # Firebase UID
    
    name: str = Field(max_length=200)
    format: str = Field(max_length=100, index=True)  # e.g., "gen9vgc2026regf"
    
    # Relational Slots
    slots: List[TeamSlot] = Relationship(back_populates="team", sa_relationship_kwargs={"cascade": "all, delete-orphan"})
    
    # Tags for organization
    tags: list[str] = Field(default=[], sa_column=Column(ARRAY(String)))
    
    # Notes for strategy, damage calcs, matchup plans (AI-parseable)
    notes: Optional[str] = Field(default=None, sa_column=Column(String))
    
    created_at: datetime = Field(default_factory=datetime.utcnow)
    updated_at: datetime = Field(default_factory=datetime.utcnow)

