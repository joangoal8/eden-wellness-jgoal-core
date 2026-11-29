"""Meal sizing and second dishes (as @eden/domain compose.ts)."""
from core.domain.portions import COMFORTABLE_SERVINGS, kcal_of, meal_targets, protein_of, servings_for
from core.domain.recipes import is_recipe_compatible, near_best

# Where a meal's second dish comes from: breakfast takes a side, lunch a first course, dinner a second dish
SIDE_CATEGORIES = {
    "breakfast": ("snack", "breakfast"),
    "lunch": ("lunch", "main"),
    "dinner": ("dinner", "main"),
    "snack": (),
}
MAX_SIDE_MINUTES = 15
MIN_SIDE_KCAL = 80  # Below this, the gap is not worth another dish


def seed_of(text: str) -> int:
    """Deterministic hash (uint32, as the app's `>>> 0`), so a batch session and the day it feeds agree."""
    value = 7
    for char in text:
        value = (value * 31 + ord(char)) % 2**32
    return value


def compose_meal(
    recipes: list[dict],
    profile: dict,
    slot: str,
    day_slots: list[str],
    main: dict | None,
    chosen_portion: float | None = None,
    max_side_minutes: float | None = None,
    supplements: dict | None = None,
) -> dict:
    """
    Sizes a meal to its share of the day. A main dish that would need more than two servings is held at
    two, and a second dish fills the remaining energy and protein. A portion the person chose is kept.
    """
    if chosen_portion is not None:
        return {"portion": chosen_portion, "side": None}
    targets = meal_targets(profile, slot, day_slots, supplements)
    full = servings_for(targets["kcal"], main) if targets and main else None
    if not targets or not main or full is None:
        return {"portion": 1, "side": None}
    if full <= COMFORTABLE_SERVINGS:
        return {"portion": full, "side": None}
    # Snacks have no second dish: two servings at most
    if not SIDE_CATEGORIES[slot]:
        return {"portion": COMFORTABLE_SERVINGS, "side": None}

    portion = COMFORTABLE_SERVINGS
    remaining = {
        "kcal": targets["kcal"] - kcal_of(main, portion),
        "protein": None if targets["protein"] is None else (max(0, targets["protein"] - protein_of(main, portion)) or None),
    }
    if remaining["kcal"] < MIN_SIDE_KCAL:
        return {"portion": portion, "side": None}

    max_minutes = min(MAX_SIDE_MINUTES, MAX_SIDE_MINUTES if max_side_minutes is None else max_side_minutes)
    candidates = [
        r for r in recipes
        if r["id"] != main["id"]
        and r["autoEligible"]
        and r["category"] in SIDE_CATEGORIES[slot]
        and r["activeMinutes"] <= max_minutes
        and is_recipe_compatible(r, profile)
    ]
    pool = near_best(candidates, remaining)
    side = pool[seed_of(f"{slot}:{main['id']}") % len(pool)] if pool else None
    side_portion = servings_for(remaining["kcal"], side) if side else None
    if not side or side_portion is None:
        return {"portion": portion, "side": None}
    return {"portion": portion, "side": {"recipe": side, "portion": min(side_portion, COMFORTABLE_SERVINGS)}}
