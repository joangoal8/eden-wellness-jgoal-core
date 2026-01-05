"""Team model for saved team compositions."""
from datetime import datetime
from typing import Any
from uuid import UUID, uuid4

from sqlmodel import Column, Field, SQLModel
from sqlalchemy.dialects.postgresql import JSONB, ARRAY
from sqlalchemy import String


class Team(SQLModel, table=True):
    """Saved team composition with Pokémon slots."""
    
    __tablename__ = "teams"
    
    id: UUID = Field(default_factory=uuid4, primary_key=True)
    user_id: str = Field(max_length=128, index=True)  # Firebase UID
    
    name: str = Field(max_length=200)
    format: str = Field(max_length=100, index=True)  # e.g., "gen9vgc2026regf"
    
    # JSONB array of Pokemon with their sets
    # Structure: [{"species": "Incineroar", "item": "...", "ability": "...", ...}]
    slots: list[dict[str, Any]] = Field(default=[], sa_column=Column(JSONB))
    
    # Tags for organization
    tags: list[str] = Field(default=[], sa_column=Column(ARRAY(String)))
    
    created_at: datetime = Field(default_factory=datetime.utcnow)
    updated_at: datetime = Field(default_factory=datetime.utcnow)
