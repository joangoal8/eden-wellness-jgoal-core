"""Replay request/response schemas."""
from datetime import datetime
from typing import Any
from uuid import UUID

from pydantic import BaseModel


class PokemonData(BaseModel):
    """Complete Pokémon data from team sheet."""
    species: str
    item: str | None = None
    ability: str | None = None
    moves: list[str] = []
    tera_type: str | None = None
    level: int = 50
    gender: str | None = None
    
    class Config:
        from_attributes = True


class PlayerData(BaseModel):
    """Player data including complete team, leads, and brought Pokemon."""
    name: str
    team: list[PokemonData]  # Full 6 Pokemon team from team sheet
    leads: list[str]  # First 2 Pokemon sent out
    brought: list[str] = []  # All 4 Pokemon brought to the battle


class TurnEventData(BaseModel):
    """Single event within a turn."""
    type: str
    player: str | None = None
    pokemon: str | None = None
    target: str | None = None
    details: dict[str, Any] = {}


class TurnLogData(BaseModel):
    """Complete log for a single turn."""
    turn: int
    events: list[TurnEventData]


class ReplayAnalytics(BaseModel):
    """Post-battle analytics extracted from the replay."""
    p1_faints: int = 0
    p2_faints: int = 0
    p1_remaining: int = 0
    p2_remaining: int = 0
    p1_tera: dict[str, str] = {}  # Pokemon -> Tera Type used
    p2_tera: dict[str, str] = {}
    moves_used: dict[str, list[str]] = {}  # "p1:Pokemon" -> [moves]


class ReplayParseRequest(BaseModel):
    """Request to parse a Showdown replay URL."""
    url: str  # Full replay URL
    team_id: UUID | None = None  # Optional: Link to a saved team
    player_name: str | None = None  # Showdown username of the uploader (for determining perspective)


class ReplayResponse(BaseModel):
    """Full replay response with complete parsed data."""
    id: UUID
    team_id: UUID | None = None
    showdown_id: str
    url: str
    format: str
    
    players: dict[str, PlayerData]  # 'p1' and 'p2'
    winner: str | None
    turns: int
    
    turn_logs: list[TurnLogData] = []
    
    tags: list[str] = []
    notes: str | None = None
    
    analytics: ReplayAnalytics | None = None
    rating_change: dict[str, int] = {}
    
    uploaded_at: datetime
    
    class Config:
        from_attributes = True


class ReplayListItem(BaseModel):
    """Compact replay for list views."""
    id: UUID
    team_id: UUID | None = None
    showdown_id: str
    format: str
    p1_name: str
    p2_name: str
    winner: str | None
    turns: int
    tags: list[str]
    p1_leads: list[str] = []
    p2_leads: list[str] = []
    uploaded_at: datetime
    
    class Config:
        from_attributes = True


class ReplayListResponse(BaseModel):
    """Paginated list of replays."""
    replays: list[ReplayListItem]
    total: int
    has_more: bool


class ReplayTagsUpdate(BaseModel):
    """Request to update replay tags."""
    tags: list[str]
