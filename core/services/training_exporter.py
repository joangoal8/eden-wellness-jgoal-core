"""
Training Exporter - Generates leak-free features for LightGBM from battle states.

Features:
- Symmetric rows (p1 and p2 perspectives)
- Only uses revealed_brought (not pX_brought)
- Wide numeric features for LightGBM
"""
from typing import Any, Optional
from uuid import UUID
from datetime import datetime

from sqlalchemy import select, delete
from sqlalchemy.ext.asyncio import AsyncSession

from core.models.battle_state import (
    ReplayPokemonRoster, ReplayTurnState, ReplayTurnPokemonState,
    ReplayTrainingRow
)
from core.models.replay import Replay


PARSER_VERSION = "1.0.0"


# =============================================================================
# FEATURE EXTRACTION
# =============================================================================

def extract_features(
    replay: Replay,
    turn_state: ReplayTurnState,
    pokemon_states: list[ReplayTurnPokemonState],
    roster: list[ReplayPokemonRoster],
    perspective: str,  # "p1" or "p2"
) -> dict[str, Any]:
    """
    Extract leak-free features from turn state.
    
    Allowed features:
    - OTS team sheets (always known)
    - Current active mons
    - Revealed brought (not full brought-4)
    - HP%, status, boosts for revealed Pokemon
    - Field/side conditions
    - Tera usage (revealed when used)
    
    Forbidden:
    - pX_brought (leakage)
    - winner (label only)
    - final remaining counts
    """
    features: dict[str, Any] = {}
    
    # Perspective mapping
    is_p1 = perspective == "p1"
    my_prefix = "my_"
    opp_prefix = "opp_"
    
    # ----- TURN INFO -----
    features["turn_no"] = turn_state.turn_no
    
    # ----- TEAM SHEET FEATURES (OTS - always known) -----
    my_roster = [r for r in roster if r.player == perspective]
    opp_roster = [r for r in roster if r.player != perspective]
    
    features[f"{my_prefix}team_count"] = len(my_roster)
    features[f"{opp_prefix}team_count"] = len(opp_roster)
    
    # ----- REVEALED BROUGHT (LEAK-FREE) -----
    my_revealed = turn_state.revealed_brought_p1 if is_p1 else turn_state.revealed_brought_p2
    opp_revealed = turn_state.revealed_brought_p2 if is_p1 else turn_state.revealed_brought_p1
    
    features[f"{my_prefix}revealed_count"] = len(my_revealed) if my_revealed else 0
    features[f"{opp_prefix}revealed_count"] = len(opp_revealed) if opp_revealed else 0
    
    # ----- ACTIVE POKEMON -----
    if is_p1:
        my_active_a = turn_state.p1_active_a_ident
        my_active_b = turn_state.p1_active_b_ident
        opp_active_a = turn_state.p2_active_a_ident
        opp_active_b = turn_state.p2_active_b_ident
    else:
        my_active_a = turn_state.p2_active_a_ident
        my_active_b = turn_state.p2_active_b_ident
        opp_active_a = turn_state.p1_active_a_ident
        opp_active_b = turn_state.p1_active_b_ident
    
    features[f"{my_prefix}active_a"] = my_active_a or ""
    features[f"{my_prefix}active_b"] = my_active_b or ""
    features[f"{opp_prefix}active_a"] = opp_active_a or ""
    features[f"{opp_prefix}active_b"] = opp_active_b or ""
    
    features[f"{my_prefix}active_count"] = sum([1 for x in [my_active_a, my_active_b] if x])
    features[f"{opp_prefix}active_count"] = sum([1 for x in [opp_active_a, opp_active_b] if x])
    
    # ----- POKEMON STATE FEATURES -----
    pkmn_by_ident = {ps.ident: ps for ps in pokemon_states}
    
    # My active Pokemon stats
    for slot, ident in [("a", my_active_a), ("b", my_active_b)]:
        prefix = f"{my_prefix}active_{slot}_"
        if ident and ident in pkmn_by_ident:
            ps = pkmn_by_ident[ident]
            features[f"{prefix}hp_pct"] = ps.hp_percent or 100
            features[f"{prefix}has_status"] = 1 if ps.status else 0
            features[f"{prefix}status"] = ps.status or ""
            features[f"{prefix}atk_boost"] = ps.boosts.get("atk", 0)
            features[f"{prefix}def_boost"] = ps.boosts.get("def", 0)
            features[f"{prefix}spa_boost"] = ps.boosts.get("spa", 0)
            features[f"{prefix}spd_boost"] = ps.boosts.get("spd", 0)
            features[f"{prefix}spe_boost"] = ps.boosts.get("spe", 0)
        else:
            features[f"{prefix}hp_pct"] = 0
            features[f"{prefix}has_status"] = 0
            features[f"{prefix}status"] = ""
            features[f"{prefix}atk_boost"] = 0
            features[f"{prefix}def_boost"] = 0
            features[f"{prefix}spa_boost"] = 0
            features[f"{prefix}spd_boost"] = 0
            features[f"{prefix}spe_boost"] = 0
    
    # Opponent active Pokemon stats
    for slot, ident in [("a", opp_active_a), ("b", opp_active_b)]:
        prefix = f"{opp_prefix}active_{slot}_"
        if ident and ident in pkmn_by_ident:
            ps = pkmn_by_ident[ident]
            features[f"{prefix}hp_pct"] = ps.hp_percent or 100
            features[f"{prefix}has_status"] = 1 if ps.status else 0
            features[f"{prefix}status"] = ps.status or ""
            features[f"{prefix}atk_boost"] = ps.boosts.get("atk", 0)
            features[f"{prefix}def_boost"] = ps.boosts.get("def", 0)
            features[f"{prefix}spa_boost"] = ps.boosts.get("spa", 0)
            features[f"{prefix}spd_boost"] = ps.boosts.get("spd", 0)
            features[f"{prefix}spe_boost"] = ps.boosts.get("spe", 0)
        else:
            features[f"{prefix}hp_pct"] = 0
            features[f"{prefix}has_status"] = 0
            features[f"{prefix}status"] = ""
            features[f"{prefix}atk_boost"] = 0
            features[f"{prefix}def_boost"] = 0
            features[f"{prefix}spa_boost"] = 0
            features[f"{prefix}spd_boost"] = 0
            features[f"{prefix}spe_boost"] = 0
    
    # ----- FIELD CONDITIONS -----
    features["field_terrain"] = turn_state.field_terrain or ""
    features["field_terrain_turns"] = turn_state.field_terrain_turns_left or 0
    features["field_weather"] = turn_state.field_weather or ""
    features["field_weather_turns"] = turn_state.field_weather_turns_left or 0
    features["trick_room_active"] = 1 if turn_state.trick_room_turns_left else 0
    features["trick_room_turns"] = turn_state.trick_room_turns_left or 0
    
    # ----- SIDE CONDITIONS -----
    if is_p1:
        my_tailwind = turn_state.p1_tailwind_turns_left
        my_reflect = turn_state.p1_reflect_turns_left
        my_light_screen = turn_state.p1_light_screen_turns_left
        my_aurora_veil = turn_state.p1_aurora_veil_turns_left
        opp_tailwind = turn_state.p2_tailwind_turns_left
        opp_reflect = turn_state.p2_reflect_turns_left
        opp_light_screen = turn_state.p2_light_screen_turns_left
        opp_aurora_veil = turn_state.p2_aurora_veil_turns_left
    else:
        my_tailwind = turn_state.p2_tailwind_turns_left
        my_reflect = turn_state.p2_reflect_turns_left
        my_light_screen = turn_state.p2_light_screen_turns_left
        my_aurora_veil = turn_state.p2_aurora_veil_turns_left
        opp_tailwind = turn_state.p1_tailwind_turns_left
        opp_reflect = turn_state.p1_reflect_turns_left
        opp_light_screen = turn_state.p1_light_screen_turns_left
        opp_aurora_veil = turn_state.p1_aurora_veil_turns_left
    
    features[f"{my_prefix}tailwind_active"] = 1 if my_tailwind else 0
    features[f"{my_prefix}tailwind_turns"] = my_tailwind or 0
    features[f"{my_prefix}reflect_active"] = 1 if my_reflect else 0
    features[f"{my_prefix}light_screen_active"] = 1 if my_light_screen else 0
    features[f"{my_prefix}aurora_veil_active"] = 1 if my_aurora_veil else 0
    
    features[f"{opp_prefix}tailwind_active"] = 1 if opp_tailwind else 0
    features[f"{opp_prefix}tailwind_turns"] = opp_tailwind or 0
    features[f"{opp_prefix}reflect_active"] = 1 if opp_reflect else 0
    features[f"{opp_prefix}light_screen_active"] = 1 if opp_light_screen else 0
    features[f"{opp_prefix}aurora_veil_active"] = 1 if opp_aurora_veil else 0
    
    # ----- AGGREGATE HP -----
    my_total_hp = 0
    my_count = 0
    opp_total_hp = 0
    opp_count = 0
    
    for ps in pokemon_states:
        if ps.ident.startswith(perspective):
            my_total_hp += ps.hp_percent or 0
            my_count += 1
        else:
            opp_total_hp += ps.hp_percent or 0
            opp_count += 1
    
    features[f"{my_prefix}total_hp_pct"] = my_total_hp
    features[f"{my_prefix}avg_hp_pct"] = my_total_hp / my_count if my_count > 0 else 0
    features[f"{opp_prefix}total_hp_pct"] = opp_total_hp
    features[f"{opp_prefix}avg_hp_pct"] = opp_total_hp / opp_count if opp_count > 0 else 0
    
    # ----- FAINT COUNTS (from revealed) -----
    my_fainted = sum(1 for ps in pokemon_states 
                     if ps.ident.startswith(perspective) and ps.hp_percent == 0)
    opp_fainted = sum(1 for ps in pokemon_states 
                      if not ps.ident.startswith(perspective) and ps.hp_percent == 0)
    
    features[f"{my_prefix}fainted_count"] = my_fainted
    features[f"{opp_prefix}fainted_count"] = opp_fainted
    
    return features


# =============================================================================
# TRAINING EXPORT
# =============================================================================

async def export_training_rows(
    session: AsyncSession,
    replay_id: UUID,
    split_key: Optional[str] = None,
) -> int:
    """
    Generate training rows for a replay from both perspectives.
    Returns count of rows created.
    """
    # Fetch replay
    result = await session.execute(select(Replay).where(Replay.id == replay_id))
    replay = result.scalar_one_or_none()
    
    if not replay:
        raise ValueError(f"Replay {replay_id} not found")
    
    # Clear existing training rows
    await session.execute(
        delete(ReplayTrainingRow).where(ReplayTrainingRow.replay_id == replay_id)
    )
    
    # Fetch roster
    result = await session.execute(
        select(ReplayPokemonRoster).where(ReplayPokemonRoster.replay_id == replay_id)
    )
    roster = result.scalars().all()
    
    # Fetch turn states
    result = await session.execute(
        select(ReplayTurnState)
        .where(ReplayTurnState.replay_id == replay_id)
        .order_by(ReplayTurnState.turn_no)
    )
    turn_states = result.scalars().all()
    
    # Fetch pokemon states
    result = await session.execute(
        select(ReplayTurnPokemonState).where(ReplayTurnPokemonState.replay_id == replay_id)
    )
    all_pokemon_states = result.scalars().all()
    
    # Group pokemon states by turn
    pokemon_by_turn: dict[int, list[ReplayTurnPokemonState]] = {}
    for ps in all_pokemon_states:
        if ps.turn_no not in pokemon_by_turn:
            pokemon_by_turn[ps.turn_no] = []
        pokemon_by_turn[ps.turn_no].append(ps)
    
    # Determine winner
    winner = replay.winner  # 'p1' or 'p2'
    
    # Default split key
    if not split_key:
        split_key = str(replay_id)
    
    # Generate rows
    rows_created = 0
    
    for turn_state in turn_states:
        pokemon_states = pokemon_by_turn.get(turn_state.turn_no, [])
        
        for perspective in ["p1", "p2"]:
            features = extract_features(
                replay=replay,
                turn_state=turn_state,
                pokemon_states=pokemon_states,
                roster=list(roster),
                perspective=perspective,
            )
            
            label_win = 1 if perspective == winner else 0
            
            row = ReplayTrainingRow(
                replay_id=replay_id,
                turn_no=turn_state.turn_no,
                perspective_player=perspective,
                features=features,
                label_win=label_win,
                split_key=split_key,
                parser_version=PARSER_VERSION,
                created_at=datetime.utcnow(),
            )
            session.add(row)
            rows_created += 1
    
    await session.commit()
    
    return rows_created
