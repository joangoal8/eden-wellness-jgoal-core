"""Batch cooking (as @eden/domain mealPrep.ts)."""
from core.domain.compose import compose_meal
from core.domain.portions import VALID_PORTIONS, default_slots, meal_targets
from core.domain.recipes import choose_batch_recipe
from core.domain.supplements import active_supplements, supplement_totals
from core.domain.time import MINUTES_PER_DAY, add_days, clock_to_minutes, monday_of

# Cooked dishes keep 3–4 days in the fridge (USDA FSIS); portions eaten later are frozen
FRIDGE_DAYS = 3
BATCH_PACKING_MINUTES = 15  # Portioning, labelling and cleaning up at the end of a session
BATCH_SLOTS = ("lunch", "dinner")
LONG_WORKDAY_MINUTES = 8 * 60
LITTLE_WEEKDAY_MINUTES = 45


def is_batch_slot(slot: str) -> bool:
    return slot in BATCH_SLOTS


def batch_coverage(profile: dict, day: int) -> dict | None:
    """
    Which session feeds a day's lunch and dinner. A session on a day off happens in the morning and covers
    that day; one on a work day happens after work, so that day still eats from the previous session.
    """
    prep = profile["meals"]["prep"]
    if prep["style"] != "batch" or not prep["days"]:
        return None
    best = None
    for session_day in prep["days"]:
        offset = (day - session_day + 7) % 7
        if offset == 0 and day in profile["work"]["days"]:
            offset = 7
        if best is None or offset < best["offset"]:
            best = {"sessionDay": session_day, "offset": offset, "frozen": offset > FRIDGE_DAYS}
    return best


def batch_recipe_for(recipes: list[dict], profile: dict, slot: str, meal_date: str, coverage: dict) -> dict | None:
    """The two dishes alternate day by day, and lunch and dinner take opposite dishes."""
    session_date = add_days(meal_date, -coverage["offset"])
    variant = (coverage["offset"] + (1 if slot == "dinner" else 0)) % 2
    # Sized for a regular day, so the same dish is chosen whichever day asks
    targets = meal_targets(profile, slot, default_slots(profile))
    return choose_batch_recipe(recipes, profile, slot, coverage["sessionDay"], monday_of(session_date), variant, targets)


def batch_dishes(
    recipes: list[dict],
    profile: dict,
    session_date: str,
    session_day: int,
    adjustments: dict,
    supplements: list[dict] | None = None,
) -> list[dict]:
    """
    What a session cooks: every lunch and dinner it covers until the next session, grouped by dish and counted
    in servings. A meal the person swapped this week is cooked fresh that day, so it is not counted.
    """
    dishes: dict[str, dict] = {}
    for offset in range(8):
        day = (session_day + offset) % 7
        coverage = batch_coverage(profile, day)
        if not coverage or coverage["sessionDay"] != session_day or coverage["offset"] != offset:
            continue
        meal_date = add_days(session_date, offset)
        week_adjustments = adjustments if monday_of(meal_date) == monday_of(session_date) else {}
        for slot in BATCH_SLOTS:
            if (week_adjustments.get("mealChoices") or {}).get(f"{day}:{slot}"):
                continue
            recipe = batch_recipe_for(recipes, profile, slot, meal_date, coverage)
            if not recipe:
                continue
            chosen = (week_adjustments.get("mealPortions") or {}).get(f"{day}:{slot}")
            meal = compose_meal(
                recipes, profile, slot, default_slots(profile), recipe,
                chosen_portion=chosen if chosen is not None and chosen in VALID_PORTIONS else None,
                supplements=supplement_totals(active_supplements(profile, supplements or [], day)),
            )
            parts = [(recipe, meal["portion"])] + ([(meal["side"]["recipe"], meal["side"]["portion"])] if meal["side"] else [])
            for part, portion in parts:
                key = f"{slot}:{part['id']}"
                dish = dishes.setdefault(key, {"recipeId": part["id"], "slot": slot, "servings": 0, "frozenServings": 0})
                dish["servings"] += portion
                if coverage["frozen"]:
                    dish["frozenServings"] += portion
    return list(dishes.values())


def batch_session_minutes(dishes: list[dict], recipes: list[dict]) -> float:
    """Active cooking time of each distinct dish, plus packing."""
    ids = {dish["recipeId"] for dish in dishes}
    active = sum(r["activeMinutes"] for r in recipes if r["id"] in ids)
    return active + BATCH_PACKING_MINUTES if active > 0 else 0


def recommend_meal_prep(profile: dict) -> dict:
    """A suggestion for the form, never applied on its own: some people prefer to cook and eat at once."""
    work = profile["work"]
    work_length = (clock_to_minutes(work["end"]) - clock_to_minutes(work["start"]) + MINUTES_PER_DAY) % MINUTES_PER_DAY
    weekday_capacity = min(profile["dailyCapacity"][:5])
    reasons = []
    if len(work["days"]) >= 4 and work_length >= LONG_WORKDAY_MINUTES:
        reasons.append("long_workdays")
    if work["days"] and profile["meals"]["lunchPrep"] == "packed":
        reasons.append("packed_lunch")
    if weekday_capacity <= LITTLE_WEEKDAY_MINUTES:
        reasons.append("little_weekday_time")
    day_off = next((d for d in (6, 5, 4, 3, 2, 1, 0) if d not in work["days"]), 6)
    days = sorted([day_off, (day_off + 3) % 7])
    return {"style": "batch", "days": days, "reasons": reasons} if reasons else {"style": "fresh", "days": days, "reasons": ["time_for_cooking"]}
