"""
Event Parser - Converts existing turn_logs into normalized ReplayEvent rows.

Features:
- Status extraction from HP strings
- Boost inference from moves (Swords Dance, Calm Mind, etc.)
- Intimidate unboost inference on switch
- Field/side condition inference from moves
- Item consumed deduplication
"""
import re
from typing import Any, Optional
from uuid import UUID

from sqlalchemy import select, delete
from sqlalchemy.ext.asyncio import AsyncSession

from core.models.battle_state import (
    ReplayEvent, ReplayPokemonRoster, ReplayPokemonInstance,
    ReplayTurnState, ReplayTurnPokemonState, ReplayRawLog
)
from core.models.replay import Replay
from core.services.battle_state_machine import (
    BattleStateMachine, BOOST_MOVES, UNBOOST_MOVES, PARSER_VERSION
)


# =============================================================================
# EVENT PARSER
# =============================================================================

class EventParser:
    """Parses turn_logs from Replay into normalized ReplayEvent rows."""
    
    def __init__(self, replay: Replay):
        self.replay = replay
        self.events: list[ReplayEvent] = []
        self.seq_counter = 0
        self.current_turn = 0
        
        # Track for deduplication
        self.seen_item_consumed: set[tuple[int, str, str]] = set()  # (turn, player, pokemon)
        
        # Track active Pokemon for identity resolution
        self.active_slots: dict[str, str] = {}  # slot -> species
        
        # Track known abilities (from team sheets)
        self.known_abilities: dict[str, str] = {}  # species -> ability
        self._init_known_abilities()
    
    def _init_known_abilities(self) -> None:
        """Initialize known abilities from team sheets."""
        for pkmn in self.replay.p1_team:
            if isinstance(pkmn, dict):
                species = pkmn.get("species", "")
                ability = pkmn.get("ability", "")
                if species and ability:
                    self.known_abilities[species.lower()] = ability.lower()
        
        for pkmn in self.replay.p2_team:
            if isinstance(pkmn, dict):
                species = pkmn.get("species", "")
                ability = pkmn.get("ability", "")
                if species and ability:
                    self.known_abilities[species.lower()] = ability.lower()
    
    def _add_event(
        self,
        event_type: str,
        actor_player: Optional[str] = None,
        actor_ident: Optional[str] = None,
        actor_slot: Optional[str] = None,
        target_ident: Optional[str] = None,
        pokemon_ref: Optional[str] = None,
        details: Optional[dict] = None,
    ) -> ReplayEvent:
        """Add a new event to the list."""
        event = ReplayEvent(
            replay_id=self.replay.id,
            turn_no=self.current_turn,
            seq=self.seq_counter,
            event_type=event_type,
            actor_player=actor_player,
            actor_ident=actor_ident,
            actor_slot=actor_slot,
            target_ident=target_ident,
            pokemon_ref=pokemon_ref,
            details=details or {},
        )
        self.events.append(event)
        self.seq_counter += 1
        return event
    
    def parse(self) -> list[ReplayEvent]:
        """Parse all turn_logs into normalized events."""
        for turn_log in self.replay.turn_logs:
            turn_num = turn_log.get("turn", 0)
            self.current_turn = turn_num
            
            events = turn_log.get("events", [])
            for event_data in events:
                self._parse_event(event_data)
        
        return self.events
    
    def _parse_event(self, event_data: dict) -> None:
        """Parse a single event from turn_logs."""
        event_type = event_data.get("type", "")
        player = event_data.get("player")
        pokemon = event_data.get("pokemon")
        target = event_data.get("target")
        details = event_data.get("details", {})
        
        # Extract slot from player (e.g., "p1a" -> player="p1", slot="a")
        slot = None
        if player and len(player) == 3:
            slot = player[2]
            player = player[:2]
        
        # Handle different event types
        handler = getattr(self, f"_parse_{event_type}", None)
        if handler:
            handler(player, slot, pokemon, target, details)
        else:
            # Generic event passthrough
            self._add_event(
                event_type=event_type,
                actor_player=player,
                actor_slot=slot,
                pokemon_ref=pokemon,
                target_ident=target,
                details=details,
            )
    
    def _parse_switch(self, player: str, slot: str, pokemon: str, target: str, details: dict) -> None:
        """Parse switch event with Intimidate inference."""
        species = details.get("species", pokemon)
        hp = details.get("hp", "100/100")
        
        # Update active slots
        slot_key = f"{player}{slot or 'a'}"
        old_species = self.active_slots.get(slot_key)
        self.active_slots[slot_key] = species
        
        # Add switch event
        self._add_event(
            event_type="switch",
            actor_player=player,
            actor_slot=slot,
            pokemon_ref=pokemon,
            details={
                "species": species,
                "hp": hp,
                "from_species": old_species,
            }
        )
        
        # Infer Intimidate if switching in a Pokemon with Intimidate
        species_lower = species.lower().replace(" ", "-")
        ability = self.known_abilities.get(species_lower, "")
        
        if ability == "intimidate":
            # Apply Intimidate unboost to all opposing active Pokemon
            opponent = "p2" if player == "p1" else "p1"
            for opp_slot in ["a", "b"]:
                opp_key = f"{opponent}{opp_slot}"
                opp_species = self.active_slots.get(opp_key)
                if opp_species:
                    self._add_event(
                        event_type="unboost",
                        actor_player=opponent,
                        actor_slot=opp_slot,
                        pokemon_ref=opp_species,
                        details={
                            "stat": "atk",
                            "amount": 1,
                            "source": "intimidate",
                            "source_pokemon": species,
                            "inferred": True,
                        }
                    )
    
    def _parse_move(self, player: str, slot: str, pokemon: str, target: str, details: dict) -> None:
        """Parse move event with boost inference."""
        move_name = details.get("move", "")
        
        # Add move event
        self._add_event(
            event_type="move",
            actor_player=player,
            actor_slot=slot,
            pokemon_ref=pokemon,
            target_ident=target,
            details=details,
        )
        
        # Normalize move name
        move_key = move_name.lower().replace(" ", "-")
        
        # Check for self-boost moves
        if move_key in BOOST_MOVES:
            boosts = BOOST_MOVES[move_key]
            for stat, amount in boosts.items():
                self._add_event(
                    event_type="boost",
                    actor_player=player,
                    actor_slot=slot,
                    pokemon_ref=pokemon,
                    details={
                        "stat": stat,
                        "amount": amount,
                        "source": move_name,
                        "inferred": True,
                    }
                )
        
        # Check for target-unboost moves
        if move_key in UNBOOST_MOVES and target:
            unboosts = UNBOOST_MOVES[move_key]
            target_player = "p2" if player == "p1" else "p1"
            for stat, amount in unboosts.items():
                self._add_event(
                    event_type="unboost",
                    actor_player=target_player,
                    pokemon_ref=target,
                    details={
                        "stat": stat,
                        "amount": abs(amount),
                        "source": move_name,
                        "source_pokemon": pokemon,
                        "inferred": True,
                    }
                )
        
        # Infer field/side conditions from specific moves
        if move_key == "trick-room":
            self._add_event(
                event_type="fieldstart",
                actor_player=player,
                details={
                    "field_type": "trick_room",
                    "duration": 5,
                    "source": move_name,
                    "inferred": True,
                }
            )
        elif move_key == "tailwind":
            self._add_event(
                event_type="sidestart",
                actor_player=player,
                details={
                    "condition": "tailwind",
                    "duration": 4,
                    "source": move_name,
                    "inferred": True,
                }
            )
        elif move_key in ["reflect"]:
            self._add_event(
                event_type="sidestart",
                actor_player=player,
                details={
                    "condition": "reflect",
                    "duration": 5,
                    "source": move_name,
                    "inferred": True,
                }
            )
        elif move_key in ["light-screen"]:
            self._add_event(
                event_type="sidestart",
                actor_player=player,
                details={
                    "condition": "light_screen",
                    "duration": 5,
                    "source": move_name,
                    "inferred": True,
                }
            )
        elif move_key in ["aurora-veil"]:
            self._add_event(
                event_type="sidestart",
                actor_player=player,
                details={
                    "condition": "aurora_veil",
                    "duration": 5,
                    "source": move_name,
                    "inferred": True,
                }
            )
        elif move_key in ["sunny-day"]:
            self._add_event(
                event_type="fieldstart",
                actor_player=player,
                details={
                    "field_type": "sun",
                    "duration": 5,
                    "source": move_name,
                    "inferred": True,
                }
            )
        elif move_key in ["rain-dance"]:
            self._add_event(
                event_type="fieldstart",
                actor_player=player,
                details={
                    "field_type": "rain",
                    "duration": 5,
                    "source": move_name,
                    "inferred": True,
                }
            )
        elif move_key in ["sandstorm"]:
            self._add_event(
                event_type="fieldstart",
                actor_player=player,
                details={
                    "field_type": "sand",
                    "duration": 5,
                    "source": move_name,
                    "inferred": True,
                }
            )
        elif move_key in ["snowscape", "hail"]:
            self._add_event(
                event_type="fieldstart",
                actor_player=player,
                details={
                    "field_type": "snow",
                    "duration": 5,
                    "source": move_name,
                    "inferred": True,
                }
            )
        elif move_key in ["grassy-terrain"]:
            self._add_event(
                event_type="fieldstart",
                actor_player=player,
                details={
                    "field_type": "grassy",
                    "duration": 5,
                    "source": move_name,
                    "inferred": True,
                }
            )
        elif move_key in ["electric-terrain"]:
            self._add_event(
                event_type="fieldstart",
                actor_player=player,
                details={
                    "field_type": "electric",
                    "duration": 5,
                    "source": move_name,
                    "inferred": True,
                }
            )
        elif move_key in ["psychic-terrain"]:
            self._add_event(
                event_type="fieldstart",
                actor_player=player,
                details={
                    "field_type": "psychic",
                    "duration": 5,
                    "source": move_name,
                    "inferred": True,
                }
            )
        elif move_key in ["misty-terrain"]:
            self._add_event(
                event_type="fieldstart",
                actor_player=player,
                details={
                    "field_type": "misty",
                    "duration": 5,
                    "source": move_name,
                    "inferred": True,
                }
            )
    
    def _parse_damage(self, player: str, slot: str, pokemon: str, target: str, details: dict) -> None:
        """Parse damage event with status extraction from HP string."""
        hp = details.get("hp", "")
        
        # Extract status from HP string
        status = None
        hp_num, hp_den, hp_percent, status = BattleStateMachine.parse_hp_string(hp)
        
        self._add_event(
            event_type="damage",
            actor_player=player,
            actor_slot=slot,
            pokemon_ref=pokemon,
            details={
                **details,
                "hp_num": hp_num,
                "hp_den": hp_den,
                "hp_percent": hp_percent,
                "status_from_hp": status,
            }
        )
        
        # If status detected, create separate status event
        if status:
            self._add_event(
                event_type="status",
                actor_player=player,
                actor_slot=slot,
                pokemon_ref=pokemon,
                details={
                    "status": status,
                    "inferred": True,
                    "source": "hp_string",
                }
            )
    
    def _parse_heal(self, player: str, slot: str, pokemon: str, target: str, details: dict) -> None:
        """Parse heal event."""
        hp = details.get("hp", "")
        hp_num, hp_den, hp_percent, status = BattleStateMachine.parse_hp_string(hp)
        
        self._add_event(
            event_type="heal",
            actor_player=player,
            actor_slot=slot,
            pokemon_ref=pokemon,
            details={
                **details,
                "hp_num": hp_num,
                "hp_den": hp_den,
                "hp_percent": hp_percent,
            }
        )
    
    def _parse_faint(self, player: str, slot: str, pokemon: str, target: str, details: dict) -> None:
        """Parse faint event."""
        self._add_event(
            event_type="faint",
            actor_player=player,
            actor_slot=slot,
            pokemon_ref=pokemon,
            details=details,
        )
    
    def _parse_terastallize(self, player: str, slot: str, pokemon: str, target: str, details: dict) -> None:
        """Parse terastallization event."""
        self._add_event(
            event_type="terastallize",
            actor_player=player,
            actor_slot=slot,
            pokemon_ref=pokemon,
            details=details,
        )
    
    def _parse_item_consumed(self, player: str, slot: str, pokemon: str, target: str, details: dict) -> None:
        """Parse item consumed with deduplication."""
        item = details.get("item", "")
        
        # Dedupe key
        dedupe_key = (self.current_turn, player or "", pokemon or "")
        
        if dedupe_key in self.seen_item_consumed:
            # Mark as deduped but still create event
            details["deduped"] = True
        else:
            self.seen_item_consumed.add(dedupe_key)
        
        self._add_event(
            event_type="item_consumed",
            actor_player=player,
            actor_slot=slot,
            pokemon_ref=pokemon,
            details=details,
        )
    
    def _parse_ability(self, player: str, slot: str, pokemon: str, target: str, details: dict) -> None:
        """Parse ability activation."""
        self._add_event(
            event_type="ability",
            actor_player=player,
            actor_slot=slot,
            pokemon_ref=pokemon,
            details=details,
        )
    
    def _parse_critical_hit(self, player: str, slot: str, pokemon: str, target: str, details: dict) -> None:
        """Parse critical hit event."""
        self._add_event(
            event_type="critical_hit",
            actor_player=player,
            actor_slot=slot,
            pokemon_ref=pokemon,
            target_ident=target,
            details=details,
        )


# =============================================================================
# ROSTER BUILDER
# =============================================================================

def build_roster(replay: Replay) -> list[ReplayPokemonRoster]:
    """Build roster entries from team sheets."""
    roster = []
    
    for idx, pkmn in enumerate(replay.p1_team):
        if isinstance(pkmn, dict):
            roster.append(ReplayPokemonRoster(
                replay_id=replay.id,
                player="p1",
                roster_slot=idx + 1,
                species=pkmn.get("species", "Unknown"),
                nickname=None,  # Nicknames often not in team sheets
                item=pkmn.get("item"),
                ability=pkmn.get("ability"),
                tera_type=pkmn.get("tera_type"),
                moves=pkmn.get("moves", []),
                level=pkmn.get("level", 50),
            ))
    
    for idx, pkmn in enumerate(replay.p2_team):
        if isinstance(pkmn, dict):
            roster.append(ReplayPokemonRoster(
                replay_id=replay.id,
                player="p2",
                roster_slot=idx + 1,
                species=pkmn.get("species", "Unknown"),
                nickname=None,
                item=pkmn.get("item"),
                ability=pkmn.get("ability"),
                tera_type=pkmn.get("tera_type"),
                moves=pkmn.get("moves", []),
                level=pkmn.get("level", 50),
            ))
    
    return roster


# =============================================================================
# FULL PIPELINE
# =============================================================================

async def process_replay_state(session: AsyncSession, replay_id: UUID) -> dict[str, int]:
    """
    Full pipeline: Parse events, reconstruct state, write to database.
    Returns counts of records created.
    """
    # Fetch replay
    result = await session.execute(select(Replay).where(Replay.id == replay_id))
    replay = result.scalar_one_or_none()
    
    if not replay:
        raise ValueError(f"Replay {replay_id} not found")
    
    # Clear existing derived data (idempotent)
    await session.execute(delete(ReplayEvent).where(ReplayEvent.replay_id == replay_id))
    await session.execute(delete(ReplayPokemonRoster).where(ReplayPokemonRoster.replay_id == replay_id))
    await session.execute(delete(ReplayTurnState).where(ReplayTurnState.replay_id == replay_id))
    await session.execute(delete(ReplayTurnPokemonState).where(ReplayTurnPokemonState.replay_id == replay_id))
    
    # Build roster
    roster = build_roster(replay)
    for r in roster:
        session.add(r)
    
    # Parse events
    parser = EventParser(replay)
    events = parser.parse()
    for e in events:
        session.add(e)
    
    # Reconstruct state
    state_machine = BattleStateMachine(replay_id)
    turn_states = []
    pokemon_states = []
    
    # Group events by turn
    events_by_turn: dict[int, list[ReplayEvent]] = {}
    for event in events:
        if event.turn_no not in events_by_turn:
            events_by_turn[event.turn_no] = []
        events_by_turn[event.turn_no].append(event)
    
    # Process each turn
    for turn_no in sorted(events_by_turn.keys()):
        state_machine.state.current_turn = turn_no
        
        for event in events_by_turn[turn_no]:
            state_machine.process_event(event)
        
        # Export state at end of turn
        turn_states.append(state_machine.export_turn_state())
        pokemon_states.extend(state_machine.export_pokemon_states())
        
        # Advance timers for next turn
        state_machine.advance_turn()
    
    # Write states
    for ts in turn_states:
        session.add(ts)
    for ps in pokemon_states:
        session.add(ps)
    
    await session.commit()
    
    return {
        "roster": len(roster),
        "events": len(events),
        "turn_states": len(turn_states),
        "pokemon_states": len(pokemon_states),
    }
