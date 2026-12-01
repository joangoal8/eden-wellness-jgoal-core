"""
The app's planner tests (packages/domain/test/planner.test.ts), ported so both engines are held to the same rules.
"""
import pytest

from core.domain.nutrition import estimate_nutrition, meal_totals
from core.domain.planner import plan_week, weekly_metrics
from core.domain.portions import ENERGY_SHARES
from core.domain.meal_prep import recommend_meal_prep
from core.domain.recipes import allergen_conflict, choose_recipe, is_recipe_compatible
from core.domain.time import add_days, monday_of
from tests.domain_fixtures import RECIPES, SUPPLEMENTS, build_profile, build_recipe

DATE = "2026-11-25"
RECIPES_BY_ID = {r["id"]: r for r in RECIPES}
EVERY = [0, 1, 2, 3, 4, 5, 6]


def plan(profile, adjustments=None):
    return plan_week(profile, RECIPES, DATE, adjustments or {})


def block(day, predicate):
    return next((b for b in day["blocks"] if predicate(b)), None)


def unplaced(day, predicate):
    return next((b for b in day["unplaced"] if predicate(b)), None)


def ids(day):
    return [b["id"] for b in day["blocks"]]


def expect_no_overlaps(day):
    blocks = sorted(day["blocks"], key=lambda b: b["start"])
    for previous, current in zip(blocks, blocks[1:]):
        assert current["start"] >= previous["end"], f"{current['id']} overlaps {previous['id']}"


# dates

def test_resolves_the_monday_of_any_week_across_month_and_year_boundaries():
    assert monday_of("2026-11-29") == "2026-11-23"
    assert monday_of("2026-11-23") == "2026-11-23"
    assert monday_of("2027-01-01") == "2026-12-28"
    assert add_days("2028-02-28", 1) == "2028-02-29"


def test_rejects_impossible_dates():
    with pytest.raises(ValueError):
        monday_of("2026-02-30")


# planWeek

def test_is_deterministic():
    assert plan(build_profile()) == plan(build_profile())


def test_uses_the_real_calendar_week():
    week = plan(build_profile())
    assert week["weekStart"] == "2026-11-23"
    assert week["days"][-1]["date"] == "2026-11-29"


def test_never_overlaps_blocks():
    for day in plan(build_profile())["days"]:
        expect_no_overlaps(day)


def test_keeps_sessions_whole_and_reports_what_does_not_fit():
    monday = plan(build_profile(dailyCapacity=[30, 120, 120, 120, 120, 180, 180]))["days"][0]
    assert not any(b["kind"] == "strength" for b in monday["blocks"])
    assert unplaced(monday, lambda b: b["kind"] == "strength")["reason"] == {
        "code": "over_daily_capacity", "neededMinutes": 70, "remainingMinutes": 30,
    }


def test_counts_focus_inside_work_rather_than_against_personal_capacity():
    monday = plan(build_profile())["days"][0]
    assert sum(b["minutes"] for b in monday["blocks"] if b["kind"] == "focus") == 120
    assert monday["usedMinutes"] == 85


def test_schedules_a_packed_lunch_prep_outside_work():
    prep = block(plan(build_profile())["days"][0], lambda b: b["id"] == "packed-lunch")
    assert prep["end"] <= 9 * 60 or prep["start"] >= 17 * 60


def test_supports_night_shifts_that_cross_midnight():
    profile = build_profile(
        rhythm="shifts", wake="14:30", bed="06:30",
        work={"days": [0, 1, 2, 3, 4], "start": "22:00", "end": "06:00", "lunchBreakMinutes": 30},
        meals={
            "times": {"breakfast": "15:00", "lunch": "19:00", "snack": "02:00", "dinner": "21:00"},
            "snackEnabled": True, "eatMinutes": 20, "lunchPrep": "cook", "prep": {"style": "fresh", "days": []},
        },
    )
    monday = plan(profile)["days"][0]
    assert monday["notices"] == []
    assert monday["bed"] == 6.5 * 60 + 1440
    assert monday["sleepOpportunityHours"] == 8
    expect_no_overlaps(monday)


def test_light_days_drop_complements_but_keep_training_at_full_length():
    monday = plan(build_profile(), {"lightDays": [0]})["days"][0]
    assert not any(b["kind"] == "learning" for b in monday["blocks"])
    assert block(monday, lambda b: b["kind"] == "strength")["minutes"] == 70


def test_reports_a_conflicting_manual_override_instead_of_moving_it_silently():
    monday = plan(build_profile(), {"scheduleOverrides": {"0:strength": "10:00"}})["days"][0]
    assert unplaced(monday, lambda b: b["id"] == "strength")["reason"] == {"code": "override_conflict", "requestedTime": "10:00"}


# safety gates

@pytest.mark.parametrize("flag", ["injury", "medical", "medication", "pregnancy", "eating", "review"])
def test_blocks_training_and_calorie_targets_when_flagged(flag):
    profile = build_profile(healthFlags=[flag])
    assert estimate_nutrition(profile) == {"available": False, "reason": "needs_professional_review"}
    week = plan(profile)
    assert not any(b["kind"] == "strength" for d in week["days"] for b in d["blocks"])
    assert unplaced(week["days"][0], lambda b: b["kind"] == "strength")["reason"]["code"] == "needs_professional_review"


def test_withholds_targets_for_minors_and_underweight_profiles():
    body = build_profile()["body"]
    assert estimate_nutrition(build_profile(body={**body, "age": 16}))["available"] is False
    assert estimate_nutrition(build_profile(body={**body, "weightKg": 55})) == {"available": False, "reason": "outside_supported_range"}


def test_computes_mifflin_st_jeor_correctly():
    estimate = estimate_nutrition(build_profile())
    assert estimate["available"] is True
    assert (estimate["restingKcal"], estimate["maintenanceKcal"], estimate["proteinGrams"]) == ([1765, 1765], [2800, 2800], [112, 160])


def test_never_schedules_vigorous_cardio_for_a_beginner():
    routines = build_profile()["routines"]
    profile = build_profile(experience="new", routines={**routines, "cardio": {**routines["cardio"], "intensity": "vigorous"}})
    assert unplaced(plan(profile)["days"][1], lambda b: b["kind"] == "cardio")["reason"]["code"] == "intensity_needs_review"


def with_allergens(recipe_id, **allergens):
    return build_recipe(recipe_id, allergens={"contains": [], "conditional": [], "toVerify": [], **allergens})


@pytest.mark.parametrize("relation", ["contains", "conditional", "toVerify"])
def test_excludes_a_recipe_where_the_allergen_is(relation):
    profile = build_profile(allergens=["milk"])
    assert allergen_conflict(with_allergens("a", **{relation: ["milk"]}), profile) == {"allergen": "milk", "relation": relation}
    assert is_recipe_compatible(with_allergens("a", **{relation: ["milk"]}), profile) is False


def test_keeps_recipes_with_other_allergens():
    assert is_recipe_compatible(with_allergens("b", contains=["eggs"]), build_profile(allergens=["milk"])) is True


def test_ignores_a_manual_meal_choice_that_violates_an_allergy():
    profile = build_profile(allergens=["milk"])
    unsafe = build_recipe("unsafe", category="lunch", allergens={"contains": ["milk"], "conditional": [], "toVerify": []})
    safe = build_recipe("safe", category="lunch")
    chosen = choose_recipe([unsafe, safe], profile, 0, "lunch", DATE, {"mealChoices": {"0:lunch": "unsafe"}})
    assert chosen["id"] == "safe"


@pytest.mark.parametrize("recipe_diet,person_diet,allowed", [
    ("varied", "varied", True),
    ("varied", "pescetarian", False),
    ("pescetarian", "pescetarian", True),
    ("pescetarian", "vegetarian", False),
    ("vegetarian", "pescetarian", True),
    ("vegetarian", "vegan", False),
    ("vegan", "vegetarian", True),
    ("vegan", "vegan", True),
])
def test_diet_compatibility(recipe_diet, person_diet, allowed):
    assert is_recipe_compatible(build_recipe("r", diet=recipe_diet), build_profile(diet=person_diet)) is allowed


# weeklyMetrics

def test_summarizes_planned_training():
    metrics = weekly_metrics(plan(build_profile()))
    assert (metrics["strengthSessions"], metrics["strengthMinutes"], metrics["cardioMinutes"], metrics["aerobicEquivalentMinutes"]) == (3, 180, 60, 60)


def test_counts_only_completed_blocks_when_asked():
    week = plan(build_profile())
    assert weekly_metrics(week, lambda date, block_id: date == "2026-11-23" and block_id == "strength")["strengthSessions"] == 1


# eating window

FASTING = {"enabled": True, "days": [0, 1, 2, 3, 4], "firstMeal": "12:00", "lastMeal": "20:00"}


def test_leaves_out_meals_before_the_window_and_moves_dinner_to_its_end():
    monday = plan(build_profile(fasting=FASTING))["days"][0]
    assert "meal-breakfast" not in ids(monday) and "packed-breakfast" not in ids(monday)
    assert block(monday, lambda b: b["id"] == "meal-dinner")["start"] == 20 * 60
    assert [m["slot"] for m in monday["meals"]] == ["lunch", "snack", "dinner"]
    assert {"code": "eating_window", "firstMeal": "12:00", "lastMeal": "20:00", "skipped": ["breakfast"]} in monday["notices"]
    expect_no_overlaps(monday)


def test_only_applies_on_the_chosen_days():
    saturday = plan(build_profile(fasting=FASTING))["days"][5]
    assert "meal-breakfast" in ids(saturday)
    assert not any(n["code"] == "eating_window" for n in saturday["notices"])


def test_is_not_applied_when_the_profile_needs_professional_review_and_says_why():
    for overrides in ({"healthFlags": ["medical"]}, {"body": {**build_profile()["body"], "age": 16}}):
        monday = plan(build_profile(**overrides, fasting=FASTING))["days"][0]
        assert "meal-breakfast" in ids(monday)
        assert {"code": "fasting_needs_review"} in monday["notices"]


def test_never_mentions_fasting_to_someone_with_a_history_of_disordered_eating():
    monday = plan(build_profile(healthFlags=["eating"], fasting=FASTING))["days"][0]
    assert "meal-breakfast" in ids(monday)
    assert not any(n["code"] in ("eating_window", "fasting_needs_review") for n in monday["notices"])


def test_handles_a_window_that_ends_after_midnight():
    monday = plan(build_profile(bed="02:00", fasting={**FASTING, "days": [0], "firstMeal": "15:00", "lastMeal": "00:30"}))["days"][0]
    assert block(monday, lambda b: b["id"] == "meal-dinner")["start"] == 20 * 60 + 30
    assert block(monday, lambda b: b["id"] == "meal-lunch")["start"] == 15 * 60
    assert "meal-breakfast" not in ids(monday)


# batch cooking (no body data, so every meal is one serving and servings count meals)

def batch(days, body=None):
    base = build_profile()
    return build_profile(body=body or {**base["body"], "age": None}, meals={**base["meals"], "prep": {"style": "batch", "days": days}})


def session(day):
    return block(day, lambda b: b["id"] == "batch")


def servings(day):
    return sum(dish["servings"] for dish in session(day)["batch"])


def frozen(day):
    return sum(dish["frozenServings"] for dish in session(day)["batch"])


def test_with_two_sessions_nothing_needs_freezing_and_weekday_meals_need_no_cooking():
    week = plan(batch([2, 6]))
    assert not any((m.get("batch") or {}).get("frozen") for d in week["days"] for m in d["meals"])
    monday = week["days"][0]
    for block_id in ("cook-lunch", "cook-dinner", "packed-lunch"):
        assert block_id not in ids(monday)
    assert [m["slot"] for m in monday["meals"] if m.get("batch")] == ["lunch", "dinner"]
    for day in week["days"]:
        expect_no_overlaps(day)


def test_runs_after_work_on_a_workday_and_before_lunch_on_a_day_off():
    week = plan(batch([2, 6]))
    assert session(week["days"][2])["start"] >= 17 * 60
    assert session(week["days"][6])["end"] <= 13 * 60
    # Sunday covers Sunday to Wednesday; Wednesday (after work) covers Thursday to Saturday
    assert servings(week["days"][6]) == 8
    assert servings(week["days"][2]) == 6


def test_with_one_weekly_session_freezes_the_portions_eaten_more_than_three_days_later():
    week = plan(batch([6]))
    assert frozen(week["days"][6]) == 6
    assert next(m for m in week["days"][3]["meals"] if m["slot"] == "lunch")["batch"] == {"sessionDay": 6, "frozen": True}
    assert next(m for m in week["days"][2]["meals"] if m["slot"] == "lunch")["batch"] == {"sessionDay": 6, "frozen": False}


def test_serves_next_week_the_dishes_this_sunday_cooks():
    profile = batch([6])
    sunday = plan(profile)["days"][6]
    next_monday = plan_week(profile, RECIPES, add_days(DATE, 7))["days"][0]
    dish_ids = [dish["recipeId"] for dish in session(sunday)["batch"]]
    for meal in (m for m in next_monday["meals"] if m.get("batch")):
        assert meal["recipeId"] in dish_ids


def test_cooks_the_servings_each_meal_is_sized_to():
    week = plan(batch([2, 6], build_profile()["body"]))
    fed = [m for day in (3, 4, 5) for m in week["days"][day]["meals"] if m.get("batch")]
    assert servings(week["days"][2]) == sum(m["portion"] + (m.get("side") or {}).get("portion", 0) for m in fed)
    assert any(m["portion"] != 1 for m in fed)


def test_cooks_a_swapped_meal_fresh_and_leaves_it_out_of_the_session():
    swapped = next(r for r in RECIPES if r["category"] == "lunch")["id"]
    week = plan(batch([2, 6]), {"mealChoices": {"5:lunch": swapped}})
    saturday_lunch = next(m for m in week["days"][5]["meals"] if m["slot"] == "lunch")
    assert saturday_lunch["recipeId"] == swapped
    assert "batch" not in saturday_lunch
    assert servings(week["days"][2]) == 5


# recommendMealPrep

def test_suggests_two_batch_sessions_to_someone_with_long_workdays_and_packed_lunches():
    assert recommend_meal_prep(build_profile()) == {"style": "batch", "days": [2, 6], "reasons": ["long_workdays", "packed_lunch"]}


def test_suggests_cooking_fresh_when_there_is_time_for_it():
    assert recommend_meal_prep(build_profile(work={**build_profile()["work"], "days": []}))["style"] == "fresh"


# portions

def mid(value):
    return (value[0] + value[1]) / 2 if value else 0


def amount(day, slot, nutrient):
    """A meal's energy or protein, main dish plus second dish."""
    meal = next(m for m in day["meals"] if m["slot"] == slot)
    main = mid(RECIPES_BY_ID[meal["recipeId"]]["nutrition"][nutrient]) * meal["portion"]
    side = mid(RECIPES_BY_ID[meal["side"]["recipeId"]]["nutrition"][nutrient]) * meal["side"]["portion"] if meal.get("side") else 0
    return main + side


def weekly(slot, nutrient, profile=None):
    return sum(amount(day, slot, nutrient) for day in plan(profile or build_profile())["days"])


def test_sizes_the_day_to_the_energy_estimate():
    profile = build_profile()
    estimate = estimate_nutrition(profile)
    target = mid(estimate["targetKcal"])
    for day in plan(profile)["days"]:
        totals = meal_totals(day, RECIPES_BY_ID)
        assert abs(mid(totals["kcal"]) - target) / target < 0.15, day["date"]


def test_puts_more_energy_in_breakfast_and_lunch_than_in_snack_and_dinner():
    assert ENERGY_SHARES["breakfast"] + ENERGY_SHARES["lunch"] > ENERGY_SHARES["snack"] + ENERGY_SHARES["dinner"]
    morning = weekly("breakfast", "kcal") + weekly("lunch", "kcal")
    evening = weekly("snack", "kcal") + weekly("dinner", "kcal")
    assert morning / (morning + evening) > 0.6
    assert weekly("lunch", "kcal") > weekly("dinner", "kcal")


def test_spreads_protein_evenly_over_breakfast_lunch_and_dinner():
    meals = [weekly(slot, "protein") for slot in ("breakfast", "lunch", "dinner")]
    average = sum(meals) / len(meals)
    for value in meals:
        assert abs(value - average) / average < 0.35


def test_completes_a_big_meal_with_a_second_dish_instead_of_piling_up_servings():
    profile = build_profile(body={**build_profile()["body"], "weightKg": 95, "heightCm": 190, "activityFactor": 1.8})
    days = plan(profile)["days"]
    portions = [p for d in days for m in d["meals"] for p in (m["portion"], (m.get("side") or {}).get("portion", 0))]
    assert max(portions) <= 2
    assert any(m.get("side") for d in days for m in d["meals"])
    for day in days:
        assert [b for b in day["unplaced"] if b["kind"] == "meal"] == []


def test_gives_a_second_dish_only_the_cooking_time_there_is_before_breakfast():
    base = build_profile()
    profile = build_profile(wake="07:30", meals={**base["meals"], "times": {**base["meals"]["times"], "breakfast": "08:00"}})
    for day in plan(profile)["days"]:
        assert [b for b in day["unplaced"] if b.get("mealSlot") == "breakfast"] == []


def test_rotates_through_every_recipe_that_fits_instead_of_repeating_one():
    # Fixture recipes differ only in protein, so a profile without a protein target finds all three equally good
    profile = build_profile(routines={**build_profile()["routines"], "strength": {"days": [], "minutes": 60}})
    lunches = {next(m for m in d["meals"] if m["slot"] == "lunch")["recipeId"] for d in plan(profile)["days"]}
    assert len(lunches) == 3


def test_keeps_the_portion_the_person_chose():
    monday = plan(build_profile(), {"mealPortions": {"0:lunch": 0.5}})["days"][0]
    assert next(m for m in monday["meals"] if m["slot"] == "lunch")["portion"] == 0.5


def test_leaves_one_serving_when_there_is_no_estimate():
    for profile in (build_profile(healthFlags=["eating"]), build_profile(body={**build_profile()["body"], "weightKg": None})):
        assert all(m["portion"] == 1 for d in plan(profile)["days"] for m in d["meals"])


# supplements

def with_stack(stack, **overrides):
    return plan_week(build_profile(supplements=stack, **overrides), RECIPES, DATE, supplements=SUPPLEMENTS)


def issues(day, supplement_id):
    return [i["code"] for i in next(s for s in day["supplements"] if s["supplementId"] == supplement_id)["issues"]]


def test_counts_a_protein_shake_towards_the_day_so_meals_provide_less_and_the_total_holds():
    def average_protein(stack):
        days = with_stack(stack)["days"]
        meals = sum(mid(meal_totals(d, RECIPES_BY_ID)["protein"]) - d["supplementTotals"]["protein"] for d in days) / len(days)
        total = sum(mid(meal_totals(d, RECIPES_BY_ID)["protein"]) for d in days) / len(days)
        return meals, total

    shake = [{"supplementId": "protein", "days": EVERY, "doses": [{"anchor": "breakfast", "servings": 1}]}]
    assert with_stack(shake)["days"][0]["supplementTotals"] == {"kcal": 110, "protein": 25}
    none_meals, none_total = average_protein([])
    shake_meals, shake_total = average_protein(shake)
    assert none_meals - shake_meals > 15
    assert abs(shake_total - none_total) / none_total < 0.1


def test_places_a_supplement_with_its_meal_or_after_training():
    week = with_stack([
        {"supplementId": "protein", "days": EVERY, "doses": [{"anchor": "training", "servings": 1}]},
        {"supplementId": "coffee", "days": EVERY, "doses": [{"anchor": "breakfast", "servings": 1}]},
    ])
    monday = week["days"][0]
    times = {s["supplementId"]: s["time"] for s in monday["supplements"]}
    assert times["protein"] == block(monday, lambda b: b["kind"] == "strength")["end"]
    assert times["coffee"] == block(monday, lambda b: b["id"] == "meal-breakfast")["start"]
    assert issues(week["days"][6], "protein") == ["moment_not_planned"]


def test_flags_caffeine_close_to_bed_and_over_the_daily_limit():
    late = with_stack([{"supplementId": "coffee", "days": EVERY, "doses": [{"anchor": "dinner", "servings": 1}]}])["days"][0]
    assert issues(late, "coffee") == ["caffeine_close_to_bed"]
    many = with_stack([{"supplementId": "coffee", "days": EVERY, "doses": [{"anchor": "breakfast", "servings": 6}]}])["days"][0]
    assert {"code": "caffeine_over_limit", "caffeineMg": 480, "limitMg": 400} in many["notices"]
    pregnant = with_stack([{"supplementId": "coffee", "days": EVERY, "doses": [{"anchor": "breakfast", "servings": 3}]}], healthFlags=["pregnancy"])["days"][0]
    assert {"code": "caffeine_over_limit", "caffeineMg": 240, "limitMg": 200} in pregnant["notices"]


def test_flags_interactions_allergens_and_diet_without_removing_anything_the_person_takes():
    day = with_stack(
        [
            {"supplementId": "turmeric", "days": EVERY, "doses": [{"anchor": "lunch", "servings": 1}]},
            {"supplementId": "whey", "days": EVERY, "doses": [{"anchor": "breakfast", "servings": 1}]},
        ],
        healthFlags=["medication"], diet="vegan", allergens=["milk"],
    )["days"][0]
    assert len(day["supplements"]) == 2
    assert issues(day, "turmeric") == ["needs_professional_review"]
    assert issues(day, "whey") == ["allergen", "diet"]


def test_ignores_ids_the_catalog_does_not_know():
    day = with_stack([{"supplementId": "unknown", "days": EVERY, "doses": [{"anchor": "breakfast", "servings": 1}]}])["days"][0]
    assert day["supplements"] == []
    assert day["supplementTotals"] == {"kcal": 0, "protein": 0}
