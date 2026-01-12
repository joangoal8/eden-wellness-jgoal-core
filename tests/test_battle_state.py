"""
Unit tests for Battle State Reconstruction Pipeline.

Tests:
- Status extraction from HP strings
- Boost updates from moves/abilities
- Field/side counters (Trick Room/Tailwind/Terrain)
- Leakage guard for brought-4 reveal logic
- Dedupe of duplicate item_consumed
"""
import pytest
from uuid import uuid4

from core.services.battle_state_machine import BattleStateMachine, PokemonState
from core.models.battle_state import ReplayEvent


# =============================================================================
# HP STRING PARSING TESTS
# =============================================================================

class TestHPParsing:
    """Test HP string parsing and status extraction."""
    
    def test_full_hp(self):
        """Test parsing full HP."""
        hp_num, hp_den, hp_pct, status = BattleStateMachine.parse_hp_string("100/100")
        assert hp_num == 100
        assert hp_den == 100
        assert hp_pct == 100
        assert status is None
    
    def test_damaged_hp(self):
        """Test parsing damaged HP."""
        hp_num, hp_den, hp_pct, status = BattleStateMachine.parse_hp_string("75/100")
        assert hp_num == 75
        assert hp_den == 100
        assert hp_pct == 75
        assert status is None
    
    def test_hp_with_burn(self):
        """Test parsing HP with burn status."""
        hp_num, hp_den, hp_pct, status = BattleStateMachine.parse_hp_string("88/100 brn")
        assert hp_num == 88
        assert hp_den == 100
        assert hp_pct == 88
        assert status == "brn"
    
    def test_hp_with_paralysis(self):
        """Test parsing HP with paralysis status."""
        hp_num, hp_den, hp_pct, status = BattleStateMachine.parse_hp_string("92/100 par")
        assert hp_num == 92
        assert hp_den == 100
        assert hp_pct == 92
        assert status == "par"
    
    def test_hp_with_sleep(self):
        """Test parsing HP with sleep status."""
        hp_num, hp_den, hp_pct, status = BattleStateMachine.parse_hp_string("100/100 slp")
        assert hp_num == 100
        assert hp_den == 100
        assert hp_pct == 100
        assert status == "slp"
    
    def test_hp_with_poison(self):
        """Test parsing HP with poison status."""
        hp_num, hp_den, hp_pct, status = BattleStateMachine.parse_hp_string("50/100 psn")
        assert hp_num == 50
        assert hp_den == 100
        assert hp_pct == 50
        assert status == "psn"
    
    def test_hp_with_toxic(self):
        """Test parsing HP with toxic status."""
        hp_num, hp_den, hp_pct, status = BattleStateMachine.parse_hp_string("30/100 tox")
        assert hp_num == 30
        assert hp_den == 100
        assert hp_pct == 30
        assert status == "tox"
    
    def test_hp_with_freeze(self):
        """Test parsing HP with freeze status."""
        hp_num, hp_den, hp_pct, status = BattleStateMachine.parse_hp_string("100/100 frz")
        assert hp_num == 100
        assert hp_den == 100
        assert hp_pct == 100
        assert status == "frz"
    
    def test_fainted(self):
        """Test parsing fainted HP."""
        hp_num, hp_den, hp_pct, status = BattleStateMachine.parse_hp_string("0 fnt")
        assert hp_num == 0
        assert hp_pct == 0
    
    def test_empty_string(self):
        """Test parsing empty HP string."""
        hp_num, hp_den, hp_pct, status = BattleStateMachine.parse_hp_string("")
        assert hp_pct == 100
        assert status is None


# =============================================================================
# BOOST TRACKING TESTS
# =============================================================================

class TestBoostTracking:
    """Test boost/unboost updates."""
    
    def setup_method(self):
        """Setup test state machine."""
        self.sm = BattleStateMachine(uuid4())
        # Add a Pokemon
        self.sm.state.pokemon_states["p1:Incineroar"] = PokemonState(
            ident="p1:Incineroar",
            species="Incineroar",
        )
        self.sm.state.identity_map["p1:Incineroar"] = "p1:Incineroar"
        self.sm.state.active_slots["p1a"] = "p1:Incineroar"
    
    def test_boost_atk(self):
        """Test attack boost."""
        event = ReplayEvent(
            replay_id=self.sm.state.replay_id,
            turn_no=1,
            seq=0,
            event_type="boost",
            actor_player="p1",
            pokemon_ref="Incineroar",
            details={"stat": "atk", "amount": 2},
        )
        self.sm.process_event(event)
        
        pkmn = self.sm.state.pokemon_states["p1:Incineroar"]
        assert pkmn.boosts["atk"] == 2
    
    def test_unboost_atk(self):
        """Test attack unboost."""
        # First boost
        self.sm.state.pokemon_states["p1:Incineroar"].boosts["atk"] = 2
        
        event = ReplayEvent(
            replay_id=self.sm.state.replay_id,
            turn_no=1,
            seq=0,
            event_type="unboost",
            actor_player="p1",
            pokemon_ref="Incineroar",
            details={"stat": "atk", "amount": 1},
        )
        self.sm.process_event(event)
        
        pkmn = self.sm.state.pokemon_states["p1:Incineroar"]
        assert pkmn.boosts["atk"] == 1
    
    def test_boost_capped_at_6(self):
        """Test boost capped at +6."""
        for _ in range(10):
            event = ReplayEvent(
                replay_id=self.sm.state.replay_id,
                turn_no=1,
                seq=0,
                event_type="boost",
                actor_player="p1",
                pokemon_ref="Incineroar",
                details={"stat": "atk", "amount": 2},
            )
            self.sm.process_event(event)
        
        pkmn = self.sm.state.pokemon_states["p1:Incineroar"]
        assert pkmn.boosts["atk"] == 6
    
    def test_unboost_capped_at_minus_6(self):
        """Test unboost capped at -6."""
        for _ in range(10):
            event = ReplayEvent(
                replay_id=self.sm.state.replay_id,
                turn_no=1,
                seq=0,
                event_type="unboost",
                actor_player="p1",
                pokemon_ref="Incineroar",
                details={"stat": "atk", "amount": 2},
            )
            self.sm.process_event(event)
        
        pkmn = self.sm.state.pokemon_states["p1:Incineroar"]
        assert pkmn.boosts["atk"] == -6


# =============================================================================
# FIELD/SIDE CONDITION TESTS
# =============================================================================

class TestFieldConditions:
    """Test field and side condition tracking."""
    
    def setup_method(self):
        """Setup test state machine."""
        self.sm = BattleStateMachine(uuid4())
    
    def test_trick_room_start(self):
        """Test Trick Room activation."""
        event = ReplayEvent(
            replay_id=self.sm.state.replay_id,
            turn_no=1,
            seq=0,
            event_type="fieldstart",
            actor_player="p1",
            details={"field_type": "trick_room", "duration": 5},
        )
        self.sm.process_event(event)
        
        assert self.sm.state.field_state.trick_room_turns_left == 5
    
    def test_trick_room_countdown(self):
        """Test Trick Room turn countdown."""
        self.sm.state.field_state.trick_room_turns_left = 5
        
        self.sm.advance_turn()
        assert self.sm.state.field_state.trick_room_turns_left == 4
        
        self.sm.advance_turn()
        assert self.sm.state.field_state.trick_room_turns_left == 3
    
    def test_trick_room_ends(self):
        """Test Trick Room ending after countdown."""
        self.sm.state.field_state.trick_room_turns_left = 1
        
        self.sm.advance_turn()
        assert self.sm.state.field_state.trick_room_turns_left is None
    
    def test_tailwind_start(self):
        """Test Tailwind activation."""
        event = ReplayEvent(
            replay_id=self.sm.state.replay_id,
            turn_no=1,
            seq=0,
            event_type="sidestart",
            actor_player="p1",
            details={"condition": "tailwind", "duration": 4},
        )
        self.sm.process_event(event)
        
        assert self.sm.state.p1_side.tailwind_turns_left == 4
    
    def test_tailwind_countdown(self):
        """Test Tailwind turn countdown."""
        self.sm.state.p1_side.tailwind_turns_left = 4
        
        self.sm.advance_turn()
        assert self.sm.state.p1_side.tailwind_turns_left == 3
    
    def test_terrain_start(self):
        """Test Terrain activation."""
        event = ReplayEvent(
            replay_id=self.sm.state.replay_id,
            turn_no=1,
            seq=0,
            event_type="fieldstart",
            actor_player="p1",
            details={"field_type": "grassy-terrain", "duration": 5},
        )
        self.sm.process_event(event)
        
        assert self.sm.state.field_state.terrain == "grassy"
        assert self.sm.state.field_state.terrain_turns_left == 5


# =============================================================================
# LEAKAGE GUARD TESTS
# =============================================================================

class TestLeakageGuard:
    """Test that brought-4 is only revealed when switched in."""
    
    def setup_method(self):
        """Setup test state machine."""
        self.sm = BattleStateMachine(uuid4())
    
    def test_revealed_starts_empty(self):
        """Test revealed starts empty."""
        assert len(self.sm.state.revealed_brought_p1) == 0
        assert len(self.sm.state.revealed_brought_p2) == 0
    
    def test_switch_reveals_pokemon(self):
        """Test switch adds to revealed."""
        event = ReplayEvent(
            replay_id=self.sm.state.replay_id,
            turn_no=1,
            seq=0,
            event_type="switch",
            actor_player="p1",
            actor_slot="a",
            pokemon_ref="Incineroar",
            details={"species": "Incineroar", "hp": "100/100"},
        )
        self.sm.process_event(event)
        
        assert "Incineroar" in self.sm.state.revealed_brought_p1
        assert len(self.sm.state.revealed_brought_p2) == 0
    
    def test_multiple_switches_accumulate(self):
        """Test multiple switches accumulate revealed."""
        for species in ["Incineroar", "Rillaboom", "Urshifu"]:
            event = ReplayEvent(
                replay_id=self.sm.state.replay_id,
                turn_no=1,
                seq=0,
                event_type="switch",
                actor_player="p1",
                actor_slot="a",
                pokemon_ref=species,
                details={"species": species, "hp": "100/100"},
            )
            self.sm.process_event(event)
        
        assert len(self.sm.state.revealed_brought_p1) == 3
        assert "Incineroar" in self.sm.state.revealed_brought_p1
        assert "Rillaboom" in self.sm.state.revealed_brought_p1
        assert "Urshifu" in self.sm.state.revealed_brought_p1
    
    def test_same_switch_no_duplicate(self):
        """Test switching same Pokemon doesn't duplicate."""
        for _ in range(3):
            event = ReplayEvent(
                replay_id=self.sm.state.replay_id,
                turn_no=1,
                seq=0,
                event_type="switch",
                actor_player="p1",
                actor_slot="a",
                pokemon_ref="Incineroar",
                details={"species": "Incineroar", "hp": "100/100"},
            )
            self.sm.process_event(event)
        
        assert len(self.sm.state.revealed_brought_p1) == 1


# =============================================================================
# STATE EXPORT TESTS
# =============================================================================

class TestStateExport:
    """Test turn state export."""
    
    def setup_method(self):
        """Setup test state machine with data."""
        self.sm = BattleStateMachine(uuid4())
        self.sm.state.current_turn = 5
        self.sm.state.active_slots["p1a"] = "p1:Incineroar"
        self.sm.state.active_slots["p2a"] = "p2:Rillaboom"
        self.sm.state.field_state.trick_room_turns_left = 3
        self.sm.state.p1_side.tailwind_turns_left = 2
        self.sm.state.revealed_brought_p1.add("Incineroar")
        self.sm.state.revealed_brought_p1.add("Flutter Mane")
        
        self.sm.state.pokemon_states["p1:Incineroar"] = PokemonState(
            ident="p1:Incineroar",
            species="Incineroar",
            hp_percent=75,
            status="brn",
            boosts={"atk": -1, "def": 0, "spa": 0, "spd": 0, "spe": 0, "accuracy": 0, "evasion": 0},
        )
    
    def test_export_turn_state(self):
        """Test exporting turn state."""
        turn_state = self.sm.export_turn_state()
        
        assert turn_state.turn_no == 5
        assert turn_state.p1_active_a_ident == "p1:Incineroar"
        assert turn_state.p2_active_a_ident == "p2:Rillaboom"
        assert turn_state.trick_room_turns_left == 3
        assert turn_state.p1_tailwind_turns_left == 2
        assert "Incineroar" in turn_state.revealed_brought_p1
        assert "Flutter Mane" in turn_state.revealed_brought_p1
    
    def test_export_pokemon_states(self):
        """Test exporting Pokemon states."""
        pokemon_states = self.sm.export_pokemon_states()
        
        assert len(pokemon_states) == 1
        ps = pokemon_states[0]
        assert ps.ident == "p1:Incineroar"
        assert ps.hp_percent == 75
        assert ps.status == "brn"
        assert ps.boosts["atk"] == -1
