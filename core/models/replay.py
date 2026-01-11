"""Replay and BattleEvent models for parsed Showdown replays."""
from datetime import datetime
from typing import Any
from uuid import UUID, uuid4

from sqlmodel import Column, Field, SQLModel
from sqlalchemy.dialects.postgresql import JSONB, ARRAY
from sqlalchemy import String, Text


class Replay(SQLModel, table=True):
    """Parsed Pokémon Showdown replay with complete team and turn data."""
    
    __tablename__ = "replays"
    
    id: UUID = Field(default_factory=uuid4, primary_key=True)
    user_id: str | None = Field(default=None, max_length=128, index=True)  # Firebase UID
    team_id: UUID | None = Field(default=None, foreign_key="teams.id", index=True)  # Link to Team
    player_name: str | None = Field(default=None, max_length=100, index=True)  # Showdown username of uploader
    player_perspective: str | None = Field(default=None, max_length=10)  # 'p1' or 'p2' - auto-detected
    
    # Showdown identifiers
    showdown_id: str = Field(unique=True, max_length=100, index=True)
    url: str = Field(sa_column=Column(Text))
    format: str = Field(max_length=100, index=True)
    
    # Player 1 complete data
    p1_name: str = Field(max_length=100)
    p1_team: list[dict[str, Any]] = Field(default=[], sa_column=Column(JSONB))  # Full team sheet
    p1_leads: list[str] = Field(default=[], sa_column=Column(ARRAY(String)))
    p1_brought: list[str] = Field(default=[], sa_column=Column(ARRAY(String)))  # 4 brought to battle
    
    # Player 2 complete data
    p2_name: str = Field(max_length=100)
    p2_team: list[dict[str, Any]] = Field(default=[], sa_column=Column(JSONB))  # Full team sheet
    p2_leads: list[str] = Field(default=[], sa_column=Column(ARRAY(String)))
    p2_brought: list[str] = Field(default=[], sa_column=Column(ARRAY(String)))  # 4 brought to battle
    
    # Battle result
    winner: str | None = Field(default=None, max_length=10, index=True)  # 'p1', 'p2', or null
    turns: int = Field(default=0)
    
    # Complete turn-by-turn log
    turn_logs: list[dict[str, Any]] = Field(default=[], sa_column=Column(JSONB))
    
    # Analytics summary
    analytics: dict[str, Any] = Field(default={}, sa_column=Column(JSONB))
    
    # Rating changes
    rating_change: dict[str, int] = Field(default={}, sa_column=Column(JSONB))
    
    # Metadata
    tags: list[str] = Field(default=[], sa_column=Column(ARRAY(String)))
    notes: str | None = Field(default=None, sa_column=Column(Text))
    
    # Timestamps
    uploaded_at: datetime = Field(default_factory=datetime.utcnow)
    created_at: datetime = Field(default_factory=datetime.utcnow)


class BattleEvent(SQLModel, table=True):
    """Individual battle event for detailed analysis.
    
    Note: Turn-by-turn logs are now stored in Replay.turn_logs JSONB.
    This table is kept for specific event queries (e.g., all faints).
    """
    
    __tablename__ = "battle_events"
    
    id: UUID = Field(default_factory=uuid4, primary_key=True)
    replay_id: UUID = Field(foreign_key="replays.id", index=True)
    
    turn: int = Field(index=True)
    event_type: str = Field(max_length=50, index=True)
    player: str = Field(max_length=10)  # 'p1', 'p2'
    pokemon: str | None = Field(default=None, max_length=100)
    target: str | None = Field(default=None, max_length=100)
    
    # Additional event details
    details: dict[str, Any] = Field(default={}, sa_column=Column(JSONB))
