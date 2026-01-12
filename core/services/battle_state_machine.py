"""
Battle State Machine - Reconstructs per-turn state from battle events.

Features:
- Deterministic state reconstruction from events
- Status extraction from HP strings
- Boost tracking (Swords Dance, Intimidate, etc.)
- Field/side condition timers
- Leak-free revealed brought tracking
"""
import re
from dataclasses import dataclass, field
from typing import Any, Optional
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from core.models.battle_state import (
    ReplayEvent, ReplayPokemonRoster, ReplayPokemonInstance,
    ReplayTurnState, ReplayTurnPokemonState
)
from core.models.replay import Replay

# =============================================================================
# CONSTANTS
# =============================================================================

PARSER_VERSION = "1.0.0"

# Default durations for Gen 9 VGC
DEFAULT_DURATIONS = {
    "trick_room": 5,
    "tailwind": 4,
    "terrain": 5,
    "weather": 5,
    "reflect": 5,
    "light_screen": 5,
    "aurora_veil": 5,
}

# Moves that grant boosts
BOOST_MOVES = {
    "swords-dance": {"atk": 2},
    "calm-mind": {"spa": 1, "spd": 1},
    "nasty-plot": {"spa": 2},
    "dragon-dance": {"atk": 1, "spe": 1},
    "quiver-dance": {"spa": 1, "spd": 1, "spe": 1},
    "bulk-up": {"atk": 1, "def": 1},
    "coil": {"atk": 1, "def": 1, "accuracy": 1},
    "shell-smash": {"atk": 2, "spa": 2, "spe": 2, "def": -1, "spd": -1},
    "belly-drum": {"atk": 6},  # Max boost
}

# Moves that unboost target
UNBOOST_MOVES = {
    "parting-shot": {"atk": -1, "spa": -1},
    "memento": {"atk": -2, "spa": -2},
    "charm": {"atk": -2},
    "fake-tears": {"spd": -2},
    "screech": {"def": -2},
    "metal-sound": {"spd": -2},
    "growl": {"atk": -1},
    "leer": {"def": -1},
    "scary-face": {"spe": -2},
    "icy-wind": {"spe": -1},
    "electroweb": {"spe": -1},
    "breaking-swipe": {"atk": -1},
    "snarl": {"spa": -1},
}

# Status tokens in HP strings
STATUS_TOKENS = {"brn", "par", "slp", "psn", "tox", "frz"}


# =============================================================================
# DATA CLASSES
# =============================================================================

@dataclass
class PokemonState:
    """Mutable state for a single Pokemon."""
    ident: str
    species: str
    nickname: Optional[str] = None
    
    hp_num: Optional[int] = None
    hp_den: Optional[int] = None
    hp_percent: int = 100
    status: Optional[str] = None
    
    boosts: dict[str, int] = field(default_factory=lambda: {
        "atk": 0, "def": 0, "spa": 0, "spd": 0, "spe": 0, "accuracy": 0, "evasion": 0
    })
    volatiles: list[str] = field(default_factory=list)
    
    item_current: Optional[str] = None
    ability_current: Optional[str] = None
    
    fainted: bool = False
    tera_used: bool = False
    tera_type: Optional[str] = None
    
    first_seen_turn: Optional[int] = None


@dataclass
class FieldState:
    """Global field conditions."""
    terrain: Optional[str] = None
    terrain_turns_left: Optional[int] = None
    terrain_start_turn: Optional[int] = None
    
    weather: Optional[str] = None
    weather_turns_left: Optional[int] = None
    weather_start_turn: Optional[int] = None
    
    trick_room_turns_left: Optional[int] = None
    trick_room_start_turn: Optional[int] = None


@dataclass
class SideState:
    """Per-player side conditions."""
    tailwind_turns_left: Optional[int] = None
    reflect_turns_left: Optional[int] = None
    light_screen_turns_left: Optional[int] = None
    aurora_veil_turns_left: Optional[int] = None


@dataclass
class BattleState:
    """Complete mutable battle state."""
    replay_id: UUID
    current_turn: int = 0
    
    # Active slots: slot -> ident
    active_slots: dict[str, Optional[str]] = field(default_factory=lambda: {
        "p1a": None, "p1b": None, "p2a": None, "p2b": None
    })
    
    # All Pokemon states by ident
    pokemon_states: dict[str, PokemonState] = field(default_factory=dict)
    
    # Field and side conditions
    field_state: FieldState = field(default_factory=FieldState)
    p1_side: SideState = field(default_factory=SideState)
    p2_side: SideState = field(default_factory=SideState)
    
    # Revealed brought tracking (leak-free)
    revealed_brought_p1: set[str] = field(default_factory=set)
    revealed_brought_p2: set[str] = field(default_factory=set)
    
    # Identity mapping: pokemon_ref -> ident
    identity_map: dict[str, str] = field(default_factory=dict)


# =============================================================================
# STATE MACHINE
# =============================================================================

class BattleStateMachine:
    """Reconstructs per-turn state from battle events."""
    
    def __init__(self, replay_id: UUID):
        self.state = BattleState(replay_id=replay_id)
        self.seq_counter = 0
    
    # -------------------------------------------------------------------------
    # HP/STATUS PARSING
    # -------------------------------------------------------------------------
    
    @staticmethod
    def parse_hp_string(hp_str: str) -> tuple[Optional[int], Optional[int], int, Optional[str]]:
        """
        Parse HP string like "88/100 brn" or "100/100" or "0 fnt".
        Returns: (hp_num, hp_den, hp_percent, status)
        """
        if not hp_str:
            return None, None, 100, None
        
        hp_str = hp_str.strip()
        status = None
        
        # Check for status token
        for token in STATUS_TOKENS:
            if token in hp_str:
                status = token
                hp_str = hp_str.replace(token, "").strip()
                break
        
        # Check for faint
        if "fnt" in hp_str or hp_str == "0":
            return 0, None, 0, status
        
        # Parse fraction
        if "/" in hp_str:
            parts = hp_str.split("/")
            try:
                hp_num = int(parts[0].strip())
                hp_den = int(parts[1].strip().split()[0])  # Handle trailing tokens
                hp_percent = int((hp_num / hp_den) * 100) if hp_den > 0 else 0
                return hp_num, hp_den, hp_percent, status
            except (ValueError, IndexError):
                pass
        
        # Try percent only
        try:
            hp_percent = int(hp_str.replace("%", "").strip())
            return None, None, hp_percent, status
        except ValueError:
            return None, None, 100, status
    
    # -------------------------------------------------------------------------
    # EVENT PROCESSING
    # -------------------------------------------------------------------------
    
    def process_event(self, event: ReplayEvent) -> None:
        """Process a single event and update state."""
        handler = getattr(self, f"_handle_{event.event_type}", None)
        if handler:
            handler(event)
    
    def _get_or_create_pokemon(self, ident: str, species: str, nickname: Optional[str] = None) -> PokemonState:
        """Get or create Pokemon state by ident."""
        if ident not in self.state.pokemon_states:
            self.state.pokemon_states[ident] = PokemonState(
                ident=ident,
                species=species,
                nickname=nickname,
                first_seen_turn=self.state.current_turn
            )
        return self.state.pokemon_states[ident]
    
    def _resolve_ident(self, pokemon_ref: str, player: str) -> Optional[str]:
        """Resolve pokemon reference to stable ident."""
        if not pokemon_ref:
            return None
        
        key = f"{player}:{pokemon_ref}"
        if key in self.state.identity_map:
            return self.state.identity_map[key]
        
        # Fallback: check active slots
        for slot_key, slot_ident in self.state.active_slots.items():
            if slot_key.startswith(player) and slot_ident:
                pkmn = self.state.pokemon_states.get(slot_ident)
                if pkmn and (pkmn.species == pokemon_ref or pkmn.nickname == pokemon_ref):
                    return slot_ident
        
        return None
    
    def _handle_switch(self, event: ReplayEvent) -> None:
        """Handle switch event."""
        player = event.actor_player
        slot = event.actor_slot or "a"
        slot_key = f"{player}{slot}"
        
        species = event.details.get("species", event.pokemon_ref)
        nickname = event.details.get("nickname")
        
        # Create stable ident
        ident = f"{player}:{species}"
        
        # Update identity map
        if event.pokemon_ref:
            self.state.identity_map[f"{player}:{event.pokemon_ref}"] = ident
        
        # Get or create Pokemon state
        pkmn = self._get_or_create_pokemon(ident, species, nickname)
        
        # Parse HP from switch
        hp_str = event.details.get("hp", "100/100")
        hp_num, hp_den, hp_percent, status = self.parse_hp_string(hp_str)
        pkmn.hp_num = hp_num
        pkmn.hp_den = hp_den
        pkmn.hp_percent = hp_percent
        if status:
            pkmn.status = status
        
        # Update active slot
        self.state.active_slots[slot_key] = ident
        
        # Track revealed brought
        if player == "p1":
            self.state.revealed_brought_p1.add(species)
        else:
            self.state.revealed_brought_p2.add(species)
    
    def _handle_damage(self, event: ReplayEvent) -> None:
        """Handle damage event."""
        ident = self._resolve_ident(event.pokemon_ref, event.actor_player or "p1")
        if not ident:
            return
        
        pkmn = self.state.pokemon_states.get(ident)
        if not pkmn:
            return
        
        hp_str = event.details.get("hp", "")
        hp_num, hp_den, hp_percent, status = self.parse_hp_string(hp_str)
        
        pkmn.hp_num = hp_num if hp_num is not None else pkmn.hp_num
        pkmn.hp_den = hp_den if hp_den is not None else pkmn.hp_den
        pkmn.hp_percent = hp_percent
        if status:
            pkmn.status = status
        
        if hp_percent == 0:
            pkmn.fainted = True
    
    def _handle_heal(self, event: ReplayEvent) -> None:
        """Handle heal event."""
        self._handle_damage(event)  # Same HP parsing logic
    
    def _handle_status(self, event: ReplayEvent) -> None:
        """Handle status infliction."""
        ident = self._resolve_ident(event.pokemon_ref, event.actor_player or "p1")
        if not ident:
            return
        
        pkmn = self.state.pokemon_states.get(ident)
        if pkmn:
            pkmn.status = event.details.get("status")
    
    def _handle_curestatus(self, event: ReplayEvent) -> None:
        """Handle status cure."""
        ident = self._resolve_ident(event.pokemon_ref, event.actor_player or "p1")
        if not ident:
            return
        
        pkmn = self.state.pokemon_states.get(ident)
        if pkmn:
            pkmn.status = None
    
    def _handle_boost(self, event: ReplayEvent) -> None:
        """Handle stat boost."""
        ident = self._resolve_ident(event.pokemon_ref, event.actor_player or "p1")
        if not ident:
            return
        
        pkmn = self.state.pokemon_states.get(ident)
        if not pkmn:
            return
        
        stat = event.details.get("stat", "").lower()
        amount = event.details.get("amount", 1)
        
        if stat in pkmn.boosts:
            pkmn.boosts[stat] = max(-6, min(6, pkmn.boosts[stat] + amount))
    
    def _handle_unboost(self, event: ReplayEvent) -> None:
        """Handle stat unboost."""
        event.details["amount"] = -abs(event.details.get("amount", 1))
        self._handle_boost(event)
    
    def _handle_clearboost(self, event: ReplayEvent) -> None:
        """Handle boost clear (Haze, Clear Smog)."""
        ident = self._resolve_ident(event.pokemon_ref, event.actor_player or "p1")
        if not ident:
            return
        
        pkmn = self.state.pokemon_states.get(ident)
        if pkmn:
            pkmn.boosts = {"atk": 0, "def": 0, "spa": 0, "spd": 0, "spe": 0, "accuracy": 0, "evasion": 0}
    
    def _handle_fieldstart(self, event: ReplayEvent) -> None:
        """Handle field condition start."""
        field_type = event.details.get("field_type", "").lower()
        duration = event.details.get("duration", DEFAULT_DURATIONS.get(field_type, 5))
        
        if "terrain" in field_type or field_type in ["grassy", "electric", "psychic", "misty"]:
            self.state.field_state.terrain = field_type.replace("-terrain", "").replace("terrain", "")
            self.state.field_state.terrain_turns_left = duration
            self.state.field_state.terrain_start_turn = self.state.current_turn
        elif "weather" in field_type or field_type in ["sun", "rain", "sand", "snow", "hail"]:
            self.state.field_state.weather = field_type
            self.state.field_state.weather_turns_left = duration
            self.state.field_state.weather_start_turn = self.state.current_turn
        elif field_type == "trick_room" or field_type == "trickroom":
            self.state.field_state.trick_room_turns_left = duration
            self.state.field_state.trick_room_start_turn = self.state.current_turn
    
    def _handle_fieldend(self, event: ReplayEvent) -> None:
        """Handle field condition end."""
        field_type = event.details.get("field_type", "").lower()
        
        if "terrain" in field_type:
            self.state.field_state.terrain = None
            self.state.field_state.terrain_turns_left = None
        elif "weather" in field_type:
            self.state.field_state.weather = None
            self.state.field_state.weather_turns_left = None
        elif "trick_room" in field_type or "trickroom" in field_type:
            self.state.field_state.trick_room_turns_left = None
    
    def _handle_sidestart(self, event: ReplayEvent) -> None:
        """Handle side condition start."""
        player = event.actor_player or "p1"
        side = self.state.p1_side if player == "p1" else self.state.p2_side
        condition = event.details.get("condition", "").lower()
        duration = event.details.get("duration", DEFAULT_DURATIONS.get(condition, 4))
        
        if "tailwind" in condition:
            side.tailwind_turns_left = duration
        elif "reflect" in condition:
            side.reflect_turns_left = duration
        elif "light_screen" in condition or "lightscreen" in condition:
            side.light_screen_turns_left = duration
        elif "aurora_veil" in condition or "auroraveil" in condition:
            side.aurora_veil_turns_left = duration
    
    def _handle_sideend(self, event: ReplayEvent) -> None:
        """Handle side condition end."""
        player = event.actor_player or "p1"
        side = self.state.p1_side if player == "p1" else self.state.p2_side
        condition = event.details.get("condition", "").lower()
        
        if "tailwind" in condition:
            side.tailwind_turns_left = None
        elif "reflect" in condition:
            side.reflect_turns_left = None
        elif "light_screen" in condition or "lightscreen" in condition:
            side.light_screen_turns_left = None
        elif "aurora_veil" in condition or "auroraveil" in condition:
            side.aurora_veil_turns_left = None
    
    def _handle_terastallize(self, event: ReplayEvent) -> None:
        """Handle terastallization."""
        ident = self._resolve_ident(event.pokemon_ref, event.actor_player or "p1")
        if not ident:
            return
        
        pkmn = self.state.pokemon_states.get(ident)
        if pkmn:
            pkmn.tera_used = True
            pkmn.tera_type = event.details.get("tera_type")
    
    def _handle_faint(self, event: ReplayEvent) -> None:
        """Handle faint event."""
        ident = self._resolve_ident(event.pokemon_ref, event.actor_player or "p1")
        if not ident:
            return
        
        pkmn = self.state.pokemon_states.get(ident)
        if pkmn:
            pkmn.fainted = True
            pkmn.hp_percent = 0
    
    def _handle_item_consumed(self, event: ReplayEvent) -> None:
        """Handle item consumption."""
        ident = self._resolve_ident(event.pokemon_ref, event.actor_player or "p1")
        if not ident:
            return
        
        pkmn = self.state.pokemon_states.get(ident)
        if pkmn:
            pkmn.item_current = None  # Item is now consumed
    
    def _handle_item_removed(self, event: ReplayEvent) -> None:
        """Handle item removal (Knock Off)."""
        self._handle_item_consumed(event)
    
    def _handle_ability(self, event: ReplayEvent) -> None:
        """Handle ability activation."""
        ident = self._resolve_ident(event.pokemon_ref, event.actor_player or "p1")
        if not ident:
            return
        
        pkmn = self.state.pokemon_states.get(ident)
        if pkmn:
            pkmn.ability_current = event.details.get("ability")
    
    def _handle_move(self, event: ReplayEvent) -> None:
        """Handle move usage - infer boosts if applicable."""
        pass  # Move effects handled separately via boost/unboost events
    
    # -------------------------------------------------------------------------
    # TURN PROCESSING
    # -------------------------------------------------------------------------
    
    def advance_turn(self) -> None:
        """Advance to next turn and decrement timers."""
        self.state.current_turn += 1
        
        # Decrement field timers
        if self.state.field_state.terrain_turns_left is not None:
            self.state.field_state.terrain_turns_left -= 1
            if self.state.field_state.terrain_turns_left <= 0:
                self.state.field_state.terrain = None
                self.state.field_state.terrain_turns_left = None
        
        if self.state.field_state.weather_turns_left is not None:
            self.state.field_state.weather_turns_left -= 1
            if self.state.field_state.weather_turns_left <= 0:
                self.state.field_state.weather = None
                self.state.field_state.weather_turns_left = None
        
        if self.state.field_state.trick_room_turns_left is not None:
            self.state.field_state.trick_room_turns_left -= 1
            if self.state.field_state.trick_room_turns_left <= 0:
                self.state.field_state.trick_room_turns_left = None
        
        # Decrement side timers
        for side in [self.state.p1_side, self.state.p2_side]:
            if side.tailwind_turns_left is not None:
                side.tailwind_turns_left -= 1
                if side.tailwind_turns_left <= 0:
                    side.tailwind_turns_left = None
            
            if side.reflect_turns_left is not None:
                side.reflect_turns_left -= 1
                if side.reflect_turns_left <= 0:
                    side.reflect_turns_left = None
            
            if side.light_screen_turns_left is not None:
                side.light_screen_turns_left -= 1
                if side.light_screen_turns_left <= 0:
                    side.light_screen_turns_left = None
            
            if side.aurora_veil_turns_left is not None:
                side.aurora_veil_turns_left -= 1
                if side.aurora_veil_turns_left <= 0:
                    side.aurora_veil_turns_left = None
    
    # -------------------------------------------------------------------------
    # STATE EXPORT
    # -------------------------------------------------------------------------
    
    def export_turn_state(self) -> ReplayTurnState:
        """Export current turn state to database model."""
        return ReplayTurnState(
            replay_id=self.state.replay_id,
            turn_no=self.state.current_turn,
            p1_active_a_ident=self.state.active_slots.get("p1a"),
            p1_active_b_ident=self.state.active_slots.get("p1b"),
            p2_active_a_ident=self.state.active_slots.get("p2a"),
            p2_active_b_ident=self.state.active_slots.get("p2b"),
            field_terrain=self.state.field_state.terrain,
            field_terrain_turns_left=self.state.field_state.terrain_turns_left,
            field_weather=self.state.field_state.weather,
            field_weather_turns_left=self.state.field_state.weather_turns_left,
            trick_room_turns_left=self.state.field_state.trick_room_turns_left,
            p1_tailwind_turns_left=self.state.p1_side.tailwind_turns_left,
            p2_tailwind_turns_left=self.state.p2_side.tailwind_turns_left,
            p1_reflect_turns_left=self.state.p1_side.reflect_turns_left,
            p2_reflect_turns_left=self.state.p2_side.reflect_turns_left,
            p1_light_screen_turns_left=self.state.p1_side.light_screen_turns_left,
            p2_light_screen_turns_left=self.state.p2_side.light_screen_turns_left,
            p1_aurora_veil_turns_left=self.state.p1_side.aurora_veil_turns_left,
            p2_aurora_veil_turns_left=self.state.p2_side.aurora_veil_turns_left,
            revealed_brought_p1=list(self.state.revealed_brought_p1),
            revealed_brought_p2=list(self.state.revealed_brought_p2),
        )
    
    def export_pokemon_states(self) -> list[ReplayTurnPokemonState]:
        """Export all Pokemon states for current turn."""
        states = []
        for ident, pkmn in self.state.pokemon_states.items():
            states.append(ReplayTurnPokemonState(
                replay_id=self.state.replay_id,
                turn_no=self.state.current_turn,
                ident=ident,
                hp_num=pkmn.hp_num,
                hp_den=pkmn.hp_den,
                hp_percent=pkmn.hp_percent,
                status=pkmn.status,
                boosts=pkmn.boosts.copy(),
                volatiles=pkmn.volatiles.copy(),
                item_current=pkmn.item_current,
                ability_current=pkmn.ability_current,
            ))
        return states
