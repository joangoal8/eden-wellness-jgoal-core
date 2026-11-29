"""Energy and protein estimates, meal totals and gaps (as @eden/domain nutrition.ts)."""
from core.domain.time import js_round

MIN_SUPPORTED_BMI = 18.5
MAX_SUPPORTED_AGE = 78
ADULT_AGE = 18
GOAL_ADJUSTMENT = {"muscle": 0.05, "fatloss": -0.1, "maintain": 0, "fitness": 0}
MIFFLIN_OFFSET = {"male": (5, 5), "female": (-161, -161), "range": (-161, 5)}
PROTEIN_G_PER_KG = (1.4, 2)
NUTRIENTS = ("kcal", "protein", "fat", "carbs")
GAP_TOLERANCE_KCAL = 100


def needs_professional_review(profile: dict) -> bool:
    age = profile["body"]["age"]
    return len(profile["healthFlags"]) > 0 or (age is not None and age < ADULT_AGE)


def _round_to_50(value: float) -> int:
    return js_round(value / 50) * 50


def estimate_nutrition(profile: dict) -> dict:
    """Mifflin-St Jeor estimate. Withheld whenever a number could cause harm or would be unreliable."""
    if needs_professional_review(profile):
        return {"available": False, "reason": "needs_professional_review"}
    body = profile["body"]
    age, weight, height = body["age"], body["weightKg"], body["heightCm"]
    if age is None or weight is None or height is None:
        return {"available": False, "reason": "missing_body_data"}
    bmi = weight / (height / 100) ** 2
    if bmi < MIN_SUPPORTED_BMI or age > MAX_SUPPORTED_AGE:
        return {"available": False, "reason": "outside_supported_range"}

    core = 10 * weight + 6.25 * height - 5 * age
    low_offset, high_offset = MIFFLIN_OFFSET[body["coefficient"]]
    resting = (core + low_offset, core + high_offset)
    maintenance = (resting[0] * body["activityFactor"], resting[1] * body["activityFactor"])
    adjustment = GOAL_ADJUSTMENT[body["goal"]]
    return {
        "available": True,
        "restingKcal": [js_round(resting[0]), js_round(resting[1])],
        "maintenanceKcal": [_round_to_50(maintenance[0]), _round_to_50(maintenance[1])],
        "targetKcal": [_round_to_50(maintenance[0] * (1 + adjustment)), _round_to_50(maintenance[1] * (1 + adjustment))],
        "adjustment": adjustment,
        "proteinGrams": (
            [js_round(weight * PROTEIN_G_PER_KG[0]), js_round(weight * PROTEIN_G_PER_KG[1])]
            if profile["routines"]["strength"]["days"]
            else None
        ),
    }


def meal_totals(day: dict, recipes_by_id: dict[str, dict]) -> dict:
    """Declared nutrition of a day's meals (main dish and second dish) plus its supplements."""
    totals = {nutrient: [0, 0] for nutrient in NUTRIENTS}
    meal_count = 0
    missing_values = 0
    for meal in day["meals"]:
        recipe = recipes_by_id.get(meal["recipeId"]) if meal["recipeId"] else None
        if not recipe:
            missing_values += 1
            continue
        meal_count += 1
        side = recipes_by_id.get(meal["side"]["recipeId"]) if meal.get("side") else None
        parts = [(recipe, meal["portion"])] + ([(side, meal["side"]["portion"])] if side else [])
        for part, portion in parts:
            for nutrient in NUTRIENTS:
                value = part["nutrition"][nutrient]
                if not value:
                    missing_values += 1
                    continue
                totals[nutrient][0] += value[0] * portion
                totals[nutrient][1] += value[1] * portion
    # Supplements count towards the day too: a protein shake is protein the meals do not need to provide.
    for nutrient in ("kcal", "protein"):
        totals[nutrient][0] += day["supplementTotals"][nutrient]
        totals[nutrient][1] += day["supplementTotals"][nutrient]
    return {**totals, "mealCount": meal_count, "missingValues": missing_values}


def nutrition_gap(day: dict, profile: dict, recipes_by_id: dict[str, dict]) -> dict:
    estimate = estimate_nutrition(profile)
    if not estimate["available"]:
        return {"kind": "unavailable", "reason": estimate["reason"]}
    totals = meal_totals(day, recipes_by_id)
    if totals["missingValues"] > 0:
        return {"kind": "incomplete"}
    deficit = estimate["targetKcal"][0] - totals["kcal"][1]
    if deficit > GAP_TOLERANCE_KCAL:
        return {"kind": "below", "kcal": js_round(deficit)}
    excess = totals["kcal"][0] - estimate["targetKcal"][1]
    if excess > GAP_TOLERANCE_KCAL:
        return {"kind": "above", "kcal": js_round(excess)}
    return {"kind": "aligned"}
