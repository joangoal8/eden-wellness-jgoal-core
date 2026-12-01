"""Recipe compatibility and selection (as @eden/domain recipes.ts)."""
import math

from core.domain.portions import fit_score
from core.domain.time import week_number

# From least to most restrictive: each diet allows everything the next one allows
DIETS = ("varied", "pescetarian", "vegetarian", "vegan")
ALLERGEN_RELATIONS = ("contains", "conditional", "toVerify")

MIN_KCAL = {"breakfast": 250, "lunch": 280, "dinner": 250, "snack": 100}
SLOT_ROTATION = {"breakfast": 0, "lunch": 0, "snack": 1, "dinner": 2}
ROTATION_POOL = 12
NEAR_BEST = 0.25  # Close fits only, so rotation adds variety without a dish that misses the targets
GOOD_FIT = 0.4  # A fit this good is fine on its own, so it always joins the rotation


def fits_diet(item: dict, profile: dict) -> bool:
    """True when the item (a recipe or a supplement) is at least as restrictive as the person's diet."""
    return DIETS.index(item["diet"]) >= DIETS.index(profile["diet"])


def allergen_conflict(recipe: dict, profile: dict) -> dict | None:
    """
    Conservative: a recipe conflicts when it contains the allergen, may contain it through an optional
    ingredient, or depends on a product that has to be checked.
    """
    for allergen in profile["allergens"]:
        for relation in ALLERGEN_RELATIONS:
            if allergen in recipe["allergens"][relation]:
                return {"allergen": allergen, "relation": relation}
    return None


def is_recipe_compatible(recipe: dict, profile: dict) -> bool:
    if recipe["requiresAirfryer"] and not profile["hasAirfryer"]:
        return False
    return fits_diet(recipe, profile) and allergen_conflict(recipe, profile) is None


def _max_prep_minutes(slot: str, profile: dict) -> int:
    if slot == "lunch":
        return max(5, profile["work"]["lunchBreakMinutes"] - profile["meals"]["eatMinutes"])
    return {"breakfast": 25, "snack": 15, "dinner": 45}[slot]


def choose_recipe(
    recipes: list[dict],
    profile: dict,
    day_index: int,
    slot: str,
    week_start: str,
    adjustments: dict | None = None,
    targets: dict | None = None,
) -> dict | None:
    """The person's choice if it is still compatible, else the rotation's pick."""
    chosen_id = ((adjustments or {}).get("mealChoices") or {}).get(f"{day_index}:{slot}")
    chosen = next((r for r in recipes if r["id"] == chosen_id), None) if chosen_id else None
    if chosen and is_recipe_compatible(chosen, profile):
        return chosen
    return _rotation_pick(recipes, profile, slot, day_index + week_number(week_start), targets)


def choose_batch_recipe(
    recipes: list[dict],
    profile: dict,
    slot: str,
    session_day: int,
    session_week_start: str,
    variant: int,
    targets: dict | None = None,
) -> dict | None:
    """
    The dish a batch-cooking session makes for a slot. Each session cooks two dishes per slot (`variant`
    0 and 1) that alternate across the days it covers.
    """
    return _rotation_pick(recipes, profile, slot, session_day + week_number(session_week_start) + variant * 7, targets)


def _rotation_pick(recipes: list[dict], profile: dict, slot: str, seed: int, targets: dict | None) -> dict | None:
    candidates = [
        r for r in recipes
        if r["autoEligible"]
        and is_recipe_compatible(r, profile)
        and (r["category"] == slot or (r["category"] == "main" and slot in ("lunch", "dinner")))
    ]
    if not candidates:
        return None
    fits_time = [r for r in candidates if r["activeMinutes"] <= _max_prep_minutes(slot, profile)]
    quick = [r for r in candidates if r["activeMinutes"] <= 45]
    # With targets, size decides: the best-fitting recipes rotate. Without them, a substantial, high-protein serving.
    ranked = (
        near_best(fits_time or quick or candidates, targets)
        if targets
        else _rank_by_protein(candidates, fits_time, quick, slot)
    )
    size = min(ROTATION_POOL, len(ranked))
    # Consecutive seeds step through the whole pool; a multiplier would skip recipes sharing a factor with it
    index = (seed + SLOT_ROTATION[slot]) % size
    return ranked[index] if index < len(ranked) else None


def _rank_by_protein(candidates: list[dict], fits_time: list[dict], quick: list[dict], slot: str) -> list[dict]:
    substantial = [r for r in fits_time if ((r["nutrition"]["kcal"] or [0])[0] or 0) >= MIN_KCAL[slot]]
    pool = substantial or quick or candidates
    return sorted(pool, key=lambda r: (-((r["nutrition"]["protein"] or [0])[0] or 0), r["id"]))


def near_best(recipes: list[dict], targets: dict) -> list[dict]:
    """Every good fit rotates, and so does anything close to the best; a clearly worse fit never does."""
    scored = sorted(((fit_score(r, targets), r) for r in recipes), key=lambda item: (_sort_score(item[0]), item[1]["id"]))
    best = scored[0][0] if scored else 0
    threshold = max(best + NEAR_BEST, GOOD_FIT)
    return [r for score, r in scored if score <= threshold]


def _sort_score(score: float) -> float:
    """NaN compares as equal in the app's comparator; keep it out of the way of real scores."""
    return math.inf if math.isnan(score) else score
