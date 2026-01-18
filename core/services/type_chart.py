"""
Type Chart - Pokemon Type Effectiveness Matrix

Full 18x18 type chart for Gen 9 damage calculations.
"""

# Type indices for matrix lookup
TYPE_TO_INDEX = {
    "normal": 0,
    "fire": 1,
    "water": 2,
    "electric": 3,
    "grass": 4,
    "ice": 5,
    "fighting": 6,
    "poison": 7,
    "ground": 8,
    "flying": 9,
    "psychic": 10,
    "bug": 11,
    "rock": 12,
    "ghost": 13,
    "dragon": 14,
    "dark": 15,
    "steel": 16,
    "fairy": 17,
}

INDEX_TO_TYPE = {v: k for k, v in TYPE_TO_INDEX.items()}

# Effectiveness matrix: CHART[attacking_type][defending_type]
# 0 = immune, 0.5 = not very effective, 1 = neutral, 2 = super effective
TYPE_CHART = [
    # Nor  Fir  Wat  Ele  Gra  Ice  Fig  Poi  Gro  Fly  Psy  Bug  Roc  Gho  Dra  Dar  Ste  Fai
    [1,   1,   1,   1,   1,   1,   1,   1,   1,   1,   1,   1,   0.5, 0,   1,   1,   0.5, 1  ],  # Normal
    [1,   0.5, 0.5, 1,   2,   2,   1,   1,   1,   1,   1,   2,   0.5, 1,   0.5, 1,   2,   1  ],  # Fire
    [1,   2,   0.5, 1,   0.5, 1,   1,   1,   2,   1,   1,   1,   2,   1,   0.5, 1,   1,   1  ],  # Water
    [1,   1,   2,   0.5, 0.5, 1,   1,   1,   0,   2,   1,   1,   1,   1,   0.5, 1,   1,   1  ],  # Electric
    [1,   0.5, 2,   1,   0.5, 1,   1,   0.5, 2,   0.5, 1,   0.5, 2,   1,   0.5, 1,   0.5, 1  ],  # Grass
    [1,   0.5, 0.5, 1,   2,   0.5, 1,   1,   2,   2,   1,   1,   1,   1,   2,   1,   0.5, 1  ],  # Ice
    [2,   1,   1,   1,   1,   2,   1,   0.5, 1,   0.5, 0.5, 0.5, 2,   0,   1,   2,   2,   0.5],  # Fighting
    [1,   1,   1,   1,   2,   1,   1,   0.5, 0.5, 1,   1,   1,   0.5, 0.5, 1,   1,   0,   2  ],  # Poison
    [1,   2,   1,   2,   0.5, 1,   1,   2,   1,   0,   1,   0.5, 2,   1,   1,   1,   2,   1  ],  # Ground
    [1,   1,   1,   0.5, 2,   1,   2,   1,   1,   1,   1,   2,   0.5, 1,   1,   1,   0.5, 1  ],  # Flying
    [1,   1,   1,   1,   1,   1,   2,   2,   1,   1,   0.5, 1,   1,   1,   1,   0,   0.5, 1  ],  # Psychic
    [1,   0.5, 1,   1,   2,   1,   0.5, 0.5, 1,   0.5, 2,   1,   1,   0.5, 1,   2,   0.5, 0.5],  # Bug
    [1,   2,   1,   1,   1,   2,   0.5, 1,   0.5, 2,   1,   2,   1,   1,   1,   1,   0.5, 1  ],  # Rock
    [0,   1,   1,   1,   1,   1,   1,   1,   1,   1,   2,   1,   1,   2,   1,   0.5, 1,   1  ],  # Ghost
    [1,   1,   1,   1,   1,   1,   1,   1,   1,   1,   1,   1,   1,   1,   2,   1,   0.5, 0  ],  # Dragon
    [1,   1,   1,   1,   1,   1,   0.5, 1,   1,   1,   2,   1,   1,   2,   1,   0.5, 1,   0.5],  # Dark
    [1,   0.5, 0.5, 0.5, 1,   2,   1,   1,   1,   1,   1,   1,   2,   1,   1,   1,   0.5, 2  ],  # Steel
    [1,   0.5, 1,   1,   1,   1,   2,   0.5, 1,   1,   1,   1,   1,   1,   2,   2,   0.5, 1  ],  # Fairy
]


def get_type_effectiveness(attack_type: str, defend_types: list[str]) -> float:
    """
    Calculate type effectiveness for an attack against a defender.
    
    Args:
        attack_type: The move's type (lowercase)
        defend_types: List of defender's types (lowercase)
    
    Returns:
        Effectiveness multiplier (0, 0.25, 0.5, 1, 2, or 4)
    """
    attack_type = attack_type.lower().strip()
    
    if attack_type not in TYPE_TO_INDEX:
        return 1.0
    
    attack_idx = TYPE_TO_INDEX[attack_type]
    effectiveness = 1.0
    
    for def_type in defend_types:
        def_type = def_type.lower().strip()
        if def_type in TYPE_TO_INDEX:
            def_idx = TYPE_TO_INDEX[def_type]
            effectiveness *= TYPE_CHART[attack_idx][def_idx]
    
    return effectiveness


def get_stab_modifier(
    attacker_types: list[str],
    move_type: str,
    tera_type: str | None = None,
    has_adaptability: bool = False,
) -> float:
    """
    Calculate STAB (Same Type Attack Bonus) modifier.
    
    Args:
        attacker_types: Pokemon's original types
        move_type: The move's type
        tera_type: Pokemon's Tera type if Terastallized
        has_adaptability: Whether Pokemon has Adaptability ability
    
    Returns:
        STAB modifier (1.0, 1.5, 2.0, or 2.25)
    """
    move_type = move_type.lower()
    attacker_types = [t.lower() for t in attacker_types]
    
    has_original_stab = move_type in attacker_types
    has_tera_stab = tera_type and move_type == tera_type.lower()
    
    # Base STAB logic
    if has_adaptability:
        # Adaptability: 2x STAB (or 2.25x with Tera matching original)
        if has_original_stab and has_tera_stab:
            return 2.25
        elif has_original_stab or has_tera_stab:
            return 2.0
        else:
            return 1.0
    else:
        # Regular STAB
        if has_original_stab and has_tera_stab:
            # Tera matches original type = 2x
            return 2.0
        elif has_original_stab or has_tera_stab:
            return 1.5
        else:
            return 1.0
