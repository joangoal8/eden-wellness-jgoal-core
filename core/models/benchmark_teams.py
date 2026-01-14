"""
Benchmark Team models - Competitive VGC teams from tournaments.
"""
from datetime import datetime, date
from typing import Any
from uuid import uuid4, UUID

from sqlalchemy import Column, Text, Index
from sqlalchemy.dialects.postgresql import JSONB
from sqlmodel import SQLModel, Field


class BenchmarkTeam(SQLModel, table=True):
    """
    A competitive VGC team from tournaments/events.
    
    Sourced from VGCPastes Repository and similar sources.
    """
    __tablename__ = "benchmark_teams"
    
    id: UUID = Field(default_factory=uuid4, primary_key=True)
    
    # Source identifiers
    source_id: str = Field(max_length=50, unique=True, index=True)  # e.g., "I1215"
    source_name: str = Field(max_length=100, default="vgcpastes")  # Source spreadsheet
    
    # Regulation and format
    regulation: str = Field(max_length=10, index=True)  # "I", "J", "H", etc.
    format: str = Field(max_length=50, default="gen9vgc2025")
    
    # Team metadata
    description: str = Field(sa_column=Column(Text))  # "Worlds 2025 Champion Team"
    author_name: str = Field(max_length=200)
    pokepaste_url: str | None = Field(default=None, sa_column=Column(Text))
    
    # Event info
    tournament: str | None = Field(default=None, max_length=200)
    placement: str | None = Field(default=None, max_length=50)  # "1st", "Top 8"
    date_shared: date | None = Field(default=None, index=True)
    
    # Team composition (6 Pokemon with basic info)
    pokemon_names: list[str] = Field(default=[], sa_column=Column(JSONB))
    pokemon_items: list[str] = Field(default=[], sa_column=Column(JSONB))
    
    # Full parsed team data (from Pokepaste)
    pokemon_details: list[dict[str, Any]] = Field(default=[], sa_column=Column(JSONB))
    has_ev_spreads: bool = Field(default=False)
    
    # Timestamps
    created_at: datetime = Field(default_factory=datetime.utcnow)
    updated_at: datetime = Field(default_factory=datetime.utcnow)
    
    # Indexes
    __table_args__ = (
        Index("ix_benchmark_teams_regulation_date", "regulation", "date_shared"),
    )
