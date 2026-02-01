"""
VGC Damage Calculator - Gen 9 Damage Calculation Engine

Accurate damage calculations for Pokemon VGC.
Based on the Smogon damage-calc formula.

Formula:
    damage = floor(((2 * level / 5 + 2) * power * A / D) / 50 + 2) * modifiers

Where modifiers include: STAB, type effectiveness, abilities, items, weather, etc.
"""
from dataclasses import dataclass, field
from typing import Any
import math
import random

from .type_chart import get_type_effectiveness, get_stab_modifier


# =============================================================================
# NATURE MODIFIERS
# =============================================================================

NATURES = {
    # Neutral natures
    "hardy": {}, "docile": {}, "serious": {}, "bashful": {}, "quirky": {},
    # Atk boosting
    "lonely": {"atk": 1.1, "def": 0.9},
    "brave": {"atk": 1.1, "spe": 0.9},
    "adamant": {"atk": 1.1, "spa": 0.9},
    "naughty": {"atk": 1.1, "spd": 0.9},
    # Def boosting
    "bold": {"def": 1.1, "atk": 0.9},
    "relaxed": {"def": 1.1, "spe": 0.9},
    "impish": {"def": 1.1, "spa": 0.9},
    "lax": {"def": 1.1, "spd": 0.9},
    # SpA boosting
    "modest": {"spa": 1.1, "atk": 0.9},
    "mild": {"spa": 1.1, "def": 0.9},
    "quiet": {"spa": 1.1, "spe": 0.9},
    "rash": {"spa": 1.1, "spd": 0.9},
    # SpD boosting
    "calm": {"spd": 1.1, "atk": 0.9},
    "gentle": {"spd": 1.1, "def": 0.9},
    "sassy": {"spd": 1.1, "spe": 0.9},
    "careful": {"spd": 1.1, "spa": 0.9},
    # Spe boosting
    "timid": {"spe": 1.1, "atk": 0.9},
    "hasty": {"spe": 1.1, "def": 0.9},
    "jolly": {"spe": 1.1, "spa": 0.9},
    "naive": {"spe": 1.1, "spd": 0.9},
}


def get_nature_modifier(nature: str | None, stat: str) -> float:
    """Get nature modifier for a stat (1.0, 1.1, or 0.9)."""
    if not nature:
        return 1.0
    nature_lower = nature.lower()
    if nature_lower not in NATURES:
        return 1.0
    return NATURES[nature_lower].get(stat, 1.0)


def calc_stat(base: int, ev: int, iv: int, level: int, nature_mod: float) -> int:
    """Calculate a non-HP stat value (Gen 3+ formula)."""
    return math.floor(((2 * base + iv + math.floor(ev / 4)) * level / 100 + 5) * nature_mod)


def calc_hp(base: int, ev: int, iv: int, level: int) -> int:
    """Calculate HP stat value (Gen 3+ formula)."""
    # Shedinja special case
    if base == 1:
        return 1
    return math.floor((2 * base + iv + math.floor(ev / 4)) * level / 100) + level + 10


def calculate_all_stats(
    base_stats: dict[str, int],
    evs: dict[str, int],
    ivs: dict[str, int],
    level: int,
    nature: str | None
) -> dict[str, int]:
    """Calculate all final stats from base stats, EVs, IVs, and nature."""
    # Default IVs to 31
    default_ivs = {"hp": 31, "atk": 31, "def": 31, "spa": 31, "spd": 31, "spe": 31}
    final_ivs = {**default_ivs, **ivs}
    
    # Default EVs to 0
    default_evs = {"hp": 0, "atk": 0, "def": 0, "spa": 0, "spd": 0, "spe": 0}
    final_evs = {**default_evs, **evs}
    
    return {
        "hp": calc_hp(base_stats.get("hp", 100), final_evs["hp"], final_ivs["hp"], level),
        "atk": calc_stat(base_stats.get("atk", 100), final_evs["atk"], final_ivs["atk"], level, get_nature_modifier(nature, "atk")),
        "def": calc_stat(base_stats.get("def", 100), final_evs["def"], final_ivs["def"], level, get_nature_modifier(nature, "def")),
        "spa": calc_stat(base_stats.get("spa", 100), final_evs["spa"], final_ivs["spa"], level, get_nature_modifier(nature, "spa")),
        "spd": calc_stat(base_stats.get("spd", 100), final_evs["spd"], final_ivs["spd"], level, get_nature_modifier(nature, "spd")),
        "spe": calc_stat(base_stats.get("spe", 100), final_evs["spe"], final_ivs["spe"], level, get_nature_modifier(nature, "spe")),
    }


# =============================================================================
# DATA CLASSES
# =============================================================================

@dataclass
class Pokemon:
    """Pokemon instance for damage calculation."""
    species: str
    level: int = 50  # VGC default
    
    # Base stats
    hp: int = 100
    attack: int = 100
    defense: int = 100
    sp_attack: int = 100
    sp_defense: int = 100
    speed: int = 100
    
    # Current HP percentage (for Eruption, etc.)
    current_hp_percent: float = 100.0
    
    # Types
    types: list[str] = field(default_factory=lambda: ["normal"])
    tera_type: str | None = None
    is_terastallized: bool = False
    
    # Ability
    ability: str | None = None
    
    # Item
    item: str | None = None
    
    # Status
    status: str | None = None  # burn, par, etc.
    
    # Stat boosts (-6 to +6)
    atk_boost: int = 0
    def_boost: int = 0
    spa_boost: int = 0
    spd_boost: int = 0
    spe_boost: int = 0
    
    def get_stat(self, stat: str, boosted: bool = True) -> int:
        """Get a stat value with optional boost applied."""
        stat_map = {
            "atk": (self.attack, self.atk_boost),
            "def": (self.defense, self.def_boost),
            "spa": (self.sp_attack, self.spa_boost),
            "spd": (self.sp_defense, self.spd_boost),
            "spe": (self.speed, self.spe_boost),
        }
        
        if stat not in stat_map:
            return 100
        
        base, boost = stat_map[stat]
        
        if not boosted or boost == 0:
            return base
        
        # Gen 3+ boost formula
        if boost > 0:
            return int(base * (2 + boost) / 2)
        else:
            return int(base * 2 / (2 - boost))


@dataclass
class Move:
    """Move data for damage calculation."""
    name: str
    power: int
    type: str
    category: str  # "physical", "special", "status"
    
    # Move flags
    is_spread: bool = False  # Hits multiple targets
    is_critical: bool = False
    makes_contact: bool = False
    priority: int = 0


@dataclass
class Field:
    """Battle field conditions."""
    weather: str | None = None  # sun, rain, sand, snow
    terrain: str | None = None  # electric, grassy, psychic, misty
    
    # Screens on defender's side
    has_reflect: bool = False
    has_light_screen: bool = False
    has_aurora_veil: bool = False
    
    # Ally support
    has_helping_hand: bool = False
    has_friend_guard: bool = False
    
    # Treasures of Ruin (active on field)
    # These reduce the opposing stat by 25% (0.75x)
    has_tablets_of_ruin: bool = False   # Reduces opponent's Atk
    has_sword_of_ruin: bool = False     # Reduces opponent's Def
    has_vessel_of_ruin: bool = False    # Reduces opponent's SpA
    has_beads_of_ruin: bool = False     # Reduces opponent's SpD
    
    # Doubles
    is_doubles: bool = True


@dataclass  
class DamageResult:
    """Result of a damage calculation."""
    min_damage: int
    max_damage: int
    min_percent: float
    max_percent: float
    rolls: list[int]  # All 16 possible damage rolls
    
    # KO chances
    ohko_chance: float = 0.0
    twohko_chance: float = 0.0
    
    # Descriptive summary
    summary: str = ""


# =============================================================================
# DAMAGE CALCULATOR
# =============================================================================

class DamageCalculator:
    """
    VGC Damage Calculator Engine.
    
    Calculates damage based on Gen 9 mechanics.
    """
    
    # Weather boost types
    WEATHER_BOOSTS = {
        "sun": {"fire": 1.5, "water": 0.5},
        "rain": {"water": 1.5, "fire": 0.5},
    }
    
    # Terrain boost types (1.3x for grounded Pokemon)
    TERRAIN_BOOSTS = {
        "electric": "electric",
        "grassy": "grass",
        "psychic": "psychic",
    }
    
    # Item damage modifiers
    ITEM_MODIFIERS = {
        # Choice items boost stat, not applied here (handled in stat calc)
        "life-orb": 1.3,
        "expert-belt": 1.2,  # Only for super effective
        # Type-boosting items
        "charcoal": 1.2,
        "mystic-water": 1.2,
        "miracle-seed": 1.2,
        "magnet": 1.2,
        "never-melt-ice": 1.2,
        "black-belt": 1.2,
        "poison-barb": 1.2,
        "soft-sand": 1.2,
        "sharp-beak": 1.2,
        "twisted-spoon": 1.2,
        "silver-powder": 1.2,
        "hard-stone": 1.2,
        "spell-tag": 1.2,
        "dragon-fang": 1.2,
        "black-glasses": 1.2,
        "metal-coat": 1.2,
        "silk-scarf": 1.2,
    }
    
    # Items that boost specific types
    TYPE_BOOST_ITEMS = {
        "charcoal": "fire",
        "mystic-water": "water",
        "miracle-seed": "grass",
        "magnet": "electric",
        "never-melt-ice": "ice",
        "black-belt": "fighting",
        "poison-barb": "poison",
        "soft-sand": "ground",
        "sharp-beak": "flying",
        "twisted-spoon": "psychic",
        "silver-powder": "bug",
        "hard-stone": "rock",
        "spell-tag": "ghost",
        "dragon-fang": "dragon",
        "black-glasses": "dark",
        "metal-coat": "steel",
        "silk-scarf": "normal",
    }
    
    # Abilities that boost attack stat
    ATTACK_BOOST_ABILITIES = {
        "huge-power": 2.0,
        "pure-power": 2.0,
        "hustle": 1.5,
        "guts": 1.5,  # When statused
        "gorilla-tactics": 1.5,
    }
    
    # Type-boosting abilities (1.5x)
    TYPE_BOOST_ABILITIES = {
        "steelworker": "steel",
        "dragons-maw": "dragon",
        "transistor": "electric",
        "rocky-payload": "rock",
    }
    
    def calculate(
        self,
        attacker: Pokemon,
        defender: Pokemon,
        move: Move,
        field: Field = None,
    ) -> DamageResult:
        """
        Calculate damage for a move.
        
        Args:
            attacker: The attacking Pokemon
            defender: The defending Pokemon
            move: The move being used
            field: Field conditions (weather, terrain, etc.)
        
        Returns:
            DamageResult with damage range and KO chances
        """
        if field is None:
            field = Field()
        
        # Status moves deal no damage
        if move.category == "status":
            return DamageResult(
                min_damage=0,
                max_damage=0,
                min_percent=0,
                max_percent=0,
                rolls=[0] * 16,
                summary=f"{move.name} is a status move"
            )
        
        # Get attacking/defending stats
        if move.category == "physical":
            attack_stat = attacker.get_stat("atk", boosted=True)
            defense_stat = defender.get_stat("def", boosted=True)
        else:  # Special
            attack_stat = attacker.get_stat("spa", boosted=True)
            defense_stat = defender.get_stat("spd", boosted=True)
        
        # Apply ability attack boosts
        attack_stat = self._apply_attack_ability(attacker, attack_stat, move)
        
        # Apply Choice Band/Specs
        if attacker.item:
            item = attacker.item.lower()
            if item == "choice-band" and move.category == "physical":
                attack_stat = int(attack_stat * 1.5)
            elif item == "choice-specs" and move.category == "special":
                attack_stat = int(attack_stat * 1.5)
        
        # === TREASURES OF RUIN ===
        # Tablets of Ruin (Wo-Chien): Reduces opponent's physical attack by 25%
        attacker_ability = attacker.ability.lower() if attacker.ability else ""
        defender_ability = defender.ability.lower() if defender.ability else ""
        
        if move.category == "physical":
            # Tablets reduces Atk -- only if attacker doesn't have it
            if (field.has_tablets_of_ruin or defender_ability == "tablets-of-ruin") and attacker_ability != "tablets-of-ruin":
                attack_stat = int(attack_stat * 0.75)
            # Sword of Ruin (Chien-Pao): Reduces opponent's Defense by 25%
            if (field.has_sword_of_ruin or attacker_ability == "sword-of-ruin") and defender_ability != "sword-of-ruin":
                defense_stat = int(defense_stat * 0.75)
        else:  # Special
            # Vessel reduces SpA -- only if attacker doesn't have it
            if (field.has_vessel_of_ruin or defender_ability == "vessel-of-ruin") and attacker_ability != "vessel-of-ruin":
                attack_stat = int(attack_stat * 0.75)
            # Beads of Ruin (Chi-Yu): Reduces opponent's SpD by 25%
            if (field.has_beads_of_ruin or attacker_ability == "beads-of-ruin") and defender_ability != "beads-of-ruin":
                defense_stat = int(defense_stat * 0.75)
        
        # Apply defense modifications (weather, etc.)
        defense_stat = self._apply_defense_modifiers(defender, defense_stat, move, field)
        
        # Base damage formula
        base_power = self._get_modified_base_power(attacker, defender, move, field)
        
        base_damage = self._calculate_base_damage(
            level=attacker.level,
            power=base_power,
            attack=attack_stat,
            defense=defense_stat
        )
        
        # Apply all modifiers and get damage rolls
        rolls = self._apply_modifiers_and_get_rolls(
            base_damage, attacker, defender, move, field
        )
        
        # Calculate percentages and KO chances
        defender_max_hp = self._calculate_hp(defender)
        
        min_damage = min(rolls)
        max_damage = max(rolls)
        min_percent = (min_damage / defender_max_hp) * 100
        max_percent = (max_damage / defender_max_hp) * 100
        
        ohko_chance = sum(1 for r in rolls if r >= defender_max_hp) / len(rolls)
        
        # Build summary
        summary = f"{attacker.species} {move.name} vs {defender.species}: "
        summary += f"{min_damage}-{max_damage} ({min_percent:.1f}%-{max_percent:.1f}%)"
        if ohko_chance > 0:
            summary += f" - {ohko_chance*100:.0f}% OHKO"
        
        return DamageResult(
            min_damage=min_damage,
            max_damage=max_damage,
            min_percent=min_percent,
            max_percent=max_percent,
            rolls=sorted(rolls),
            ohko_chance=ohko_chance,
            summary=summary
        )
    
    def _calculate_base_damage(
        self, level: int, power: int, attack: int, defense: int
    ) -> int:
        """Calculate base damage before modifiers."""
        # floor(((2 * level / 5 + 2) * power * A / D) / 50 + 2)
        damage = ((2 * level // 5 + 2) * power * attack // defense) // 50 + 2
        return damage
    
    def _calculate_hp(self, pokemon: Pokemon) -> int:
        """Calculate Pokemon's max HP from base stat."""
        # HP formula: (2 * base + IV + EV/4) * level / 100 + level + 10
        # Simplified for level 50 with max EVs
        return (2 * pokemon.hp + 31 + 63) * 50 // 100 + 50 + 10
    
    def _get_modified_base_power(
        self, attacker: Pokemon, defender: Pokemon, move: Move, field: Field
    ) -> int:
        """Get modified base power accounting for items, abilities, etc."""
        power = move.power
        move_type = move.type.lower()
        
        # Type-boosting items
        if attacker.item:
            item = attacker.item.lower()
            if item in self.TYPE_BOOST_ITEMS:
                if self.TYPE_BOOST_ITEMS[item] == move_type:
                    power = int(power * 1.2)
        
        # Type-boosting abilities
        if attacker.ability:
            ability = attacker.ability.lower()
            if ability in self.TYPE_BOOST_ABILITIES:
                if self.TYPE_BOOST_ABILITIES[ability] == move_type:
                    power = int(power * 1.5)
        
        # Technician (60 BP or less)
        if attacker.ability and attacker.ability.lower() == "technician" and power <= 60:
            power = int(power * 1.5)
        
        return power
    
    def _apply_attack_ability(
        self, attacker: Pokemon, attack_stat: int, move: Move
    ) -> int:
        """Apply ability modifiers to attack stat."""
        if not attacker.ability:
            return attack_stat
        
        ability = attacker.ability.lower()
        
        # Huge Power / Pure Power
        if ability in ("huge-power", "pure-power") and move.category == "physical":
            return int(attack_stat * 2)
        
        # Hustle
        if ability == "hustle" and move.category == "physical":
            return int(attack_stat * 1.5)
        
        # Guts (when statused)
        if ability == "guts" and attacker.status and move.category == "physical":
            return int(attack_stat * 1.5)
        
        # Gorilla Tactics
        if ability == "gorilla-tactics" and move.category == "physical":
            return int(attack_stat * 1.5)
        
        return attack_stat
    
    def _apply_defense_modifiers(
        self, defender: Pokemon, defense_stat: int, move: Move, field: Field
    ) -> int:
        """Apply modifiers to defense stat."""
        # Sand SpD boost
        if field.weather == "sand" and "rock" in [t.lower() for t in defender.types]:
            if move.category == "special":
                defense_stat = int(defense_stat * 1.5)
        
        # Snow Def boost for Ice types (Gen 9)
        if field.weather == "snow" and "ice" in [t.lower() for t in defender.types]:
            if move.category == "physical":
                defense_stat = int(defense_stat * 1.5)
        
        return defense_stat
    
    def _apply_modifiers_and_get_rolls(
        self,
        base_damage: int,
        attacker: Pokemon,
        defender: Pokemon,
        move: Move,
        field: Field,
    ) -> list[int]:
        """Apply all damage modifiers and calculate all 16 damage rolls."""
        
        move_type = move.type.lower()
        
        # Get defender types (use Tera type if Terastallized)
        if defender.is_terastallized and defender.tera_type:
            defender_types = [defender.tera_type.lower()]
        else:
            defender_types = [t.lower() for t in defender.types]
        
        # Get attacker types
        attacker_types = [t.lower() for t in attacker.types]
        tera_type = attacker.tera_type.lower() if attacker.is_terastallized and attacker.tera_type else None
        
        # === CALCULATE MODIFIERS ===
        
        # Type effectiveness
        effectiveness = get_type_effectiveness(move_type, defender_types)
        
        # STAB
        has_adaptability = attacker.ability and attacker.ability.lower() == "adaptability"
        stab = get_stab_modifier(attacker_types, move_type, tera_type, has_adaptability)
        
        # Weather
        weather_mod = 1.0
        if field.weather and field.weather.lower() in self.WEATHER_BOOSTS:
            weather_boosts = self.WEATHER_BOOSTS[field.weather.lower()]
            weather_mod = weather_boosts.get(move_type, 1.0)
        
        # Terrain (grounded check simplified)
        terrain_mod = 1.0
        if field.terrain and field.terrain.lower() in self.TERRAIN_BOOSTS:
            terrain_type = self.TERRAIN_BOOSTS[field.terrain.lower()]
            if terrain_type == move_type:
                terrain_mod = 1.3
        
        # Spread move penalty in doubles
        spread_mod = 0.75 if (move.is_spread and field.is_doubles) else 1.0
        
        # Critical hit
        crit_mod = 1.5 if move.is_critical else 1.0
        
        # Burn (halves physical damage)
        burn_mod = 0.5 if (attacker.status == "burn" and move.category == "physical" and 
                         attacker.ability and attacker.ability.lower() != "guts") else 1.0
        
        # Screens
        screen_mod = 1.0
        if not move.is_critical:
            if move.category == "physical" and (field.has_reflect or field.has_aurora_veil):
                screen_mod = 0.5
            elif move.category == "special" and (field.has_light_screen or field.has_aurora_veil):
                screen_mod = 0.5
        
        # Helping Hand
        helping_hand_mod = 1.5 if field.has_helping_hand else 1.0
        
        # Friend Guard
        friend_guard_mod = 0.75 if field.has_friend_guard else 1.0
        
        # Item modifiers
        item_mod = 1.0
        if attacker.item:
            item = attacker.item.lower()
            if item == "life-orb":
                item_mod = 1.3
            elif item == "expert-belt" and effectiveness > 1:
                item_mod = 1.2
        
        # Combined modifier
        combined_mod = (
            stab * effectiveness * weather_mod * terrain_mod * 
            spread_mod * crit_mod * burn_mod * screen_mod * 
            helping_hand_mod * friend_guard_mod * item_mod
        )
        
        # Calculate all 16 damage rolls (85-100%)
        rolls = []
        for rand_factor in range(85, 101):
            damage = int(base_damage * rand_factor / 100)
            damage = int(damage * combined_mod)
            damage = max(1, damage)  # Minimum 1 damage
            rolls.append(damage)
        
        return rolls


# =============================================================================
# CONVENIENCE FUNCTIONS
# =============================================================================

def calculate_damage(
    attacker: dict | Pokemon,
    defender: dict | Pokemon,
    move: dict | Move,
    field: dict | Field | None = None,
) -> DamageResult:
    """
    Convenience function to calculate damage.
    
    Accepts dicts or dataclass instances.
    """
    calc = DamageCalculator()
    
    # Convert dicts to dataclasses if needed
    if isinstance(attacker, dict):
        attacker = Pokemon(**attacker)
    if isinstance(defender, dict):
        defender = Pokemon(**defender)
    if isinstance(move, dict):
        move = Move(**move)
    if isinstance(field, dict):
        field = Field(**field)
    
    return calc.calculate(attacker, defender, move, field)
