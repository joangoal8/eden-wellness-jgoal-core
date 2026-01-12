"""
Battle State Models for ML-ready replay analysis.

These tables store normalized events and per-turn reconstructed state
for training LightGBM models on VGC replay data.
"""
from datetime import datetime
from typing import Any, Optional
from uuid import UUID, uuid4

from sqlmodel import Column, Field, SQLModel, Relationship
from sqlalchemy.dialects.postgresql import JSONB, ARRAY
from sqlalchemy import String, Text, Integer, Boolean, Index


# =============================================================================
# RAW LOG STORAGE
# =============================================================================

class ReplayRawLog(SQLModel, table=True):
    """Store fetched raw log text for reprocessing."""
    __tablename__ = "replay_raw_logs"
    
    replay_id: UUID = Field(primary_key=True, foreign_key="replays.id")
    raw_log_text: Optional[str] = Field(default=None, sa_column=Column(Text))
    raw_log_json: Optional[dict[str, Any]] = Field(default=None, sa_column=Column(JSONB))
    fetched_at: datetime = Field(default_factory=datetime.utcnow)
    parser_version: str = Field(default="1.0.0", max_length=20)


# =============================================================================
# NORMALIZED EVENT STREAM
# =============================================================================

class ReplayEvent(SQLModel, table=True):
    """Normalized event stream from battle log."""
    __tablename__ = "replay_events"
    __table_args__ = (
        Index("ix_replay_events_replay_turn_seq", "replay_id", "turn_no", "seq"),
        Index("ix_replay_events_replay_type", "replay_id", "event_type"),
    )
    
    id: UUID = Field(default_factory=uuid4, primary_key=True)
    replay_id: UUID = Field(foreign_key="replays.id", index=True)
    turn_no: int = Field(ge=0)  # Turn 0 = team preview/setup
    seq: int = Field(ge=0)  # Event order within turn
    
    event_type: str = Field(max_length=50, index=True)
    # Event types: switch, move, move_result, damage, heal, status, curestatus,
    # boost, unboost, clearboost, fieldstart, fieldend, sidestart, sideend,
    # item_consumed, item_removed, ability, terastallize, faint, critical_hit
    
    actor_player: Optional[str] = Field(default=None, max_length=10)  # p1/p2
    actor_ident: Optional[str] = Field(default=None, max_length=20)  # p1a/p1b/p2a/p2b
    actor_slot: Optional[str] = Field(default=None, max_length=2)  # a/b
    target_ident: Optional[str] = Field(default=None, max_length=20)
    pokemon_ref: Optional[str] = Field(default=None, max_length=100)  # Raw nickname/species
    
    details: dict[str, Any] = Field(default={}, sa_column=Column(JSONB))
    # details may contain: move_name, damage_amount, status_inflicted, boost_stat,
    # boost_amount, field_type, duration, inferred, assumption, deduped, etc.


# =============================================================================
# POKEMON ROSTER (OTS 6)
# =============================================================================

class ReplayPokemonRoster(SQLModel, table=True):
    """OTS (Open Team Sheet) 6 Pokemon per player per replay."""
    __tablename__ = "replay_pokemon_roster"
    __table_args__ = (
        Index("ix_roster_replay_player", "replay_id", "player"),
    )
    
    id: UUID = Field(default_factory=uuid4, primary_key=True)
    replay_id: UUID = Field(foreign_key="replays.id", index=True)
    player: str = Field(max_length=10)  # p1/p2
    roster_slot: int = Field(ge=1, le=6)
    
    species: str = Field(max_length=100, index=True)
    nickname: Optional[str] = Field(default=None, max_length=100)
    item: Optional[str] = Field(default=None, max_length=100)
    ability: Optional[str] = Field(default=None, max_length=100)
    tera_type: Optional[str] = Field(default=None, max_length=50)
    moves: list[str] = Field(default=[], sa_column=Column(JSONB))
    level: int = Field(default=50)


# =============================================================================
# POKEMON INSTANCES (IDENTITY MAPPING)
# =============================================================================

class ReplayPokemonInstance(SQLModel, table=True):
    """Identity mapping of Pokemon in battle (nickname -> species -> stable ident)."""
    __tablename__ = "replay_pokemon_instances"
    __table_args__ = (
        Index("ix_instance_replay_player_ident", "replay_id", "player", "ident"),
    )
    
    id: UUID = Field(default_factory=uuid4, primary_key=True)
    replay_id: UUID = Field(foreign_key="replays.id", index=True)
    player: str = Field(max_length=10)  # p1/p2
    ident: str = Field(max_length=20)  # Stable identifier: p1:1, p1:2, ... or p1a/p1b dynamic
    
    canonical_species: str = Field(max_length=100)
    nickname: Optional[str] = Field(default=None, max_length=100)
    
    # Battle state tracking
    first_seen_turn: Optional[int] = Field(default=None)
    revealed_turn: Optional[int] = Field(default=None)
    fainted_turn: Optional[int] = Field(default=None)
    
    # Tera tracking
    tera_used: bool = Field(default=False)
    tera_type_used: Optional[str] = Field(default=None, max_length=50)
    
    # Current state (may change during battle)
    item_current: Optional[str] = Field(default=None, max_length=100)
    ability_current: Optional[str] = Field(default=None, max_length=100)


# =============================================================================
# PER-TURN FIELD/SIDE STATE
# =============================================================================

class ReplayTurnState(SQLModel, table=True):
    """Per-turn field and side conditions with timers."""
    __tablename__ = "replay_turn_state"
    __table_args__ = (
        Index("ix_turn_state_replay_turn", "replay_id", "turn_no"),
    )
    
    id: UUID = Field(default_factory=uuid4, primary_key=True)
    replay_id: UUID = Field(foreign_key="replays.id", index=True)
    turn_no: int = Field(ge=0)
    
    # Active Pokemon per slot
    p1_active_a_ident: Optional[str] = Field(default=None, max_length=20)
    p1_active_b_ident: Optional[str] = Field(default=None, max_length=20)
    p2_active_a_ident: Optional[str] = Field(default=None, max_length=20)
    p2_active_b_ident: Optional[str] = Field(default=None, max_length=20)
    
    # Field conditions (global)
    field_terrain: Optional[str] = Field(default=None, max_length=50)  # grassy/electric/psychic/misty
    field_terrain_turns_left: Optional[int] = Field(default=None)
    field_weather: Optional[str] = Field(default=None, max_length=50)  # sun/rain/sand/snow/hail
    field_weather_turns_left: Optional[int] = Field(default=None)
    trick_room_turns_left: Optional[int] = Field(default=None)
    
    # Side conditions (per player)
    p1_tailwind_turns_left: Optional[int] = Field(default=None)
    p2_tailwind_turns_left: Optional[int] = Field(default=None)
    p1_reflect_turns_left: Optional[int] = Field(default=None)
    p2_reflect_turns_left: Optional[int] = Field(default=None)
    p1_light_screen_turns_left: Optional[int] = Field(default=None)
    p2_light_screen_turns_left: Optional[int] = Field(default=None)
    p1_aurora_veil_turns_left: Optional[int] = Field(default=None)
    p2_aurora_veil_turns_left: Optional[int] = Field(default=None)
    
    # Revealed brought (leak-free tracking)
    revealed_brought_p1: list[str] = Field(default=[], sa_column=Column(JSONB))
    revealed_brought_p2: list[str] = Field(default=[], sa_column=Column(JSONB))


# =============================================================================
# PER-TURN POKEMON STATE
# =============================================================================

class ReplayTurnPokemonState(SQLModel, table=True):
    """Per-turn HP, status, and boosts for each Pokemon."""
    __tablename__ = "replay_turn_pokemon_state"
    __table_args__ = (
        Index("ix_turn_pokemon_state_replay_turn", "replay_id", "turn_no"),
        Index("ix_turn_pokemon_state_replay_ident", "replay_id", "ident", "turn_no"),
    )
    
    id: UUID = Field(default_factory=uuid4, primary_key=True)
    replay_id: UUID = Field(foreign_key="replays.id", index=True)
    turn_no: int = Field(ge=0)
    ident: str = Field(max_length=20)  # p1:1, p1a, etc.
    
    # HP tracking
    hp_num: Optional[int] = Field(default=None)  # Current HP number
    hp_den: Optional[int] = Field(default=None)  # Max HP denominator
    hp_percent: Optional[int] = Field(default=None)  # Percent (0-100)
    
    # Status condition
    status: Optional[str] = Field(default=None, max_length=10)  # brn/par/slp/psn/tox/frz
    
    # Stat boosts: {atk: int, def: int, spa: int, spd: int, spe: int, acc: int, eva: int}
    boosts: dict[str, int] = Field(default={}, sa_column=Column(JSONB))
    
    # Volatiles (optional): protect, substitute, taunt, etc.
    volatiles: list[str] = Field(default=[], sa_column=Column(JSONB))
    
    # Current item/ability
    item_current: Optional[str] = Field(default=None, max_length=100)
    ability_current: Optional[str] = Field(default=None, max_length=100)


# =============================================================================
# TRAINING ROWS (MATERIALIZED FOR ML)
# =============================================================================

class ReplayTrainingRow(SQLModel, table=True):
    """Materialized training set for LightGBM - leak-free features."""
    __tablename__ = "replay_training_rows"
    __table_args__ = (
        Index("ix_training_replay_turn_perspective", "replay_id", "turn_no", "perspective_player"),
        Index("ix_training_label_win", "label_win"),
        Index("ix_training_split_key", "split_key"),
    )
    
    id: UUID = Field(default_factory=uuid4, primary_key=True)
    replay_id: UUID = Field(foreign_key="replays.id", index=True)
    turn_no: int = Field(ge=0)
    perspective_player: str = Field(max_length=10)  # p1/p2 (for symmetric training)
    
    # Features (JSON for flexibility, can expand to wide columns)
    features: dict[str, Any] = Field(default={}, sa_column=Column(JSONB))
    
    # Label
    label_win: int = Field(ge=0, le=1)  # 1 if perspective_player won, 0 otherwise
    
    # CV grouping
    split_key: Optional[str] = Field(default=None, max_length=100, index=True)  # e.g., player or replay_id
    
    # Metadata
    parser_version: str = Field(default="1.0.0", max_length=20)
    created_at: datetime = Field(default_factory=datetime.utcnow)
