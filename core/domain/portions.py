"""Meal targets and servings (as @eden/domain portions.ts)."""
import math

from core.domain.fasting import eating_window, meal_time_in_window
from core.domain.nutrition import estimate_nutrition
from core.domain.time import js_div, js_round, minutes_on_plan_day

# A front-loaded day: a generous breakfast, lunch as the main meal and a lighter dinner
ENERGY_SHARES = {"breakfast": 0.3, "lunch": 0.4, "snack": 0.1, "dinner": 0.2}
# Protein is spread evenly over the main meals rather than following energy
PROTEIN_SHARES = {"breakfast": 0.3, "lunch": 0.3, "snack": 0.1, "dinner": 0.3}

VALID_PORTIONS = (0.5, 1, 1.5, 2, 2.5, 3)  # Portions a person can pick by hand
PORTION_STEP = 0.25
MIN_PORTION = 0.5
MAX_PORTION = 2.5
# Servings above this look odd on a plate, so a second dish completes the meal instead
COMFORTABLE_SERVINGS = 2

NO_SUPPLEMENTS = {"kcal": 0, "protein": 0}


def middle(value) -> float:
    return (value[0] + value[1]) / 2


def _share(shares: dict, slot: str, day_slots: list[str]) -> float:
    return shares[slot] / sum(shares[s] for s in day_slots)


def meal_targets(profile: dict, slot: str, day_slots: list[str], supplements: dict | None = None) -> dict | None:
    """
    This meal's part of the day's energy and protein, over the meals actually planned that day.
    None when there is no estimate: missing body data, or a profile that needs review.
    """
    supplements = supplements or NO_SUPPLEMENTS
    estimate = estimate_nutrition(profile)
    if not estimate["available"] or slot not in day_slots:
        return None
    day_kcal = max(0, middle(estimate["targetKcal"]) - supplements["kcal"])
    day_protein = max(0, middle(estimate["proteinGrams"]) - supplements["protein"]) if estimate["proteinGrams"] else None
    return {
        "kcal": day_kcal * _share(ENERGY_SHARES, slot, day_slots),
        "protein": None if day_protein is None else day_protein * _share(PROTEIN_SHARES, slot, day_slots),
    }


def servings_for(kcal: float, recipe: dict) -> float | None:
    """Recipe servings that reach `kcal`, in quarter steps."""
    per_serving = middle(recipe["nutrition"]["kcal"]) if recipe["nutrition"]["kcal"] else 0
    if per_serving <= 0:
        return None
    steps = js_round(kcal / per_serving / PORTION_STEP) * PORTION_STEP
    return min(MAX_PORTION, max(MIN_PORTION, steps))


def default_slots(profile: dict) -> list[str]:
    """The slots a day would plan without an eating window: what batch sessions size their dishes for."""
    return ["breakfast", "lunch", "snack", "dinner"] if profile["meals"]["snackEnabled"] else ["breakfast", "lunch", "dinner"]


def planned_meals(profile: dict, day: int, wake: float, adjustments: dict | None = None) -> list[dict]:
    """
    The meals a day plans and when: the snack only if enabled, only what fits the eating window, and the person's
    own changes for that day. A time they set by hand is kept as they set it, and a meal they skip is left out,
    so the others are sized to cover the day.
    """
    adjustments = adjustments or {}
    fasting = eating_window(profile, day, wake)
    meals = []
    for slot in default_slots(profile):
        if f"{day}:meal-{slot}" in (adjustments.get("skippedBlocks") or []):
            continue
        chosen = (adjustments.get("mealTimes") or {}).get(f"{day}:{slot}")
        if chosen:
            meals.append({"slot": slot, "time": minutes_on_plan_day(chosen, wake)})
            continue
        preferred = minutes_on_plan_day(profile["meals"]["times"][slot], wake)
        time = meal_time_in_window(slot, preferred, fasting["window"]) if fasting["kind"] == "active" else preferred
        if time is not None:
            meals.append({"slot": slot, "time": time})
    return meals


def fit_score(recipe: dict, targets: dict) -> float:
    """Relative error in energy plus protein once sized, and a penalty above two servings. Lower is better."""
    servings = servings_for(targets["kcal"], recipe)
    if servings is None:
        return math.inf
    energy = js_div(abs(middle(recipe["nutrition"]["kcal"]) * servings - targets["kcal"]), targets["kcal"])
    if not targets["protein"]:
        protein = 0
    elif recipe["nutrition"]["protein"]:
        protein = js_div(abs(middle(recipe["nutrition"]["protein"]) * servings - targets["protein"]), targets["protein"])
    else:
        protein = 1
    return energy + protein + max(0, servings - COMFORTABLE_SERVINGS) * 0.4


def kcal_of(recipe: dict, servings: float) -> float:
    return middle(recipe["nutrition"]["kcal"]) * servings if recipe["nutrition"]["kcal"] else 0


def protein_of(recipe: dict, servings: float) -> float:
    return middle(recipe["nutrition"]["protein"]) * servings if recipe["nutrition"]["protein"] else 0
