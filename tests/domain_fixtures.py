"""Test fixtures of the app's domain package (packages/domain/test/fixtures.ts), in Python."""
import copy


def build_profile(**overrides) -> dict:
    profile = {
        "name": "Test",
        "goals": ["energy", "growth"],
        "rhythm": "fixed",
        "experience": "established",
        "preferredWindow": "split",
        "wake": "07:00",
        "bed": "23:00",
        "work": {"days": [0, 1, 2, 3, 4], "start": "09:00", "end": "17:00", "lunchBreakMinutes": 60},
        "meals": {
            "times": {"breakfast": "07:45", "lunch": "13:00", "snack": "17:30", "dinner": "20:30"},
            "snackEnabled": True,
            "eatMinutes": 20,
            "lunchPrep": "packed",
            "prep": {"style": "fresh", "days": [2, 6]},
        },
        "body": {"age": 33, "weightKg": 80, "heightCm": 180, "coefficient": "male", "goal": "maintain", "activityFactor": 1.6},
        "supplements": [],
        "fasting": {"enabled": False, "days": [0, 1, 2, 3, 4], "firstMeal": "12:00", "lastMeal": "20:00"},
        "healthFlags": [],
        "diet": "varied",
        "allergens": [],
        "equipment": "gym",
        "hasAirfryer": False,
        "dailyCapacity": [120, 120, 120, 120, 120, 180, 180],
        "transitionMinutes": 10,
        "complementScale": 1,
        "routines": {
            "strength": {"days": [0, 2, 4], "minutes": 60},
            "cardio": {"days": [1, 3], "minutes": 40, "intensity": "moderate", "mode": "cycle"},
            "prep": {"days": [5], "minutes": 45},
            "learning": {"days": [0, 2], "minutes": 15},
            "connection": {"days": [6], "minutes": 30},
            "focus": {"days": [0, 2], "minutes": 120},
            "sauna": {"days": [6], "minutes": 15, "enabled": False},
            "cold": {"days": [1], "minutes": 2, "enabled": False},
            "practiceKnown": False,
        },
    }
    profile.update(copy.deepcopy(overrides))
    return profile


def build_recipe(id: str, **overrides) -> dict:
    return {
        "id": id,
        "title": id,
        "category": "main",
        "diet": "varied",
        "allergens": {"contains": [], "conditional": [], "toVerify": []},
        "allergenStatus": "draft",
        "requiresAirfryer": False,
        "autoEligible": True,
        "activeMinutes": 15,
        "nutrition": {"kcal": [500, 550], "protein": [30, 35], "fat": [15, 20], "carbs": [50, 60]},
        **overrides,
    }


# Low, medium and high protein at similar energy, so the planner has a real choice to make
RECIPES = [
    build_recipe(
        f"{category}-{n}",
        category=category,
        activeMinutes=5 if category == "snack" else 10,
        nutrition=(
            {"kcal": [150, 180], "protein": [10, 12], "fat": [5, 6], "carbs": [15, 18]}
            if category == "snack"
            else {"kcal": [500, 550], "protein": [15 * n, 15 * n + 5], "fat": [15, 20], "carbs": [50, 60]}
        ),
    )
    for category in ("breakfast", "lunch", "snack", "dinner")
    for n in (1, 2, 3)
]

# A small stand-in for the content catalog: the domain must not depend on it
SUPPLEMENTS = [
    {"id": "protein", "category": "protein", "nutrition": {"kcal": 110, "protein": 25}, "caffeineMg": 0, "diet": "vegan", "allergens": [], "cautions": []},
    {"id": "whey", "category": "protein", "nutrition": {"kcal": 110, "protein": 25}, "caffeineMg": 0, "diet": "vegetarian", "allergens": ["milk"], "cautions": []},
    {"id": "coffee", "category": "beverage", "nutrition": None, "caffeineMg": 80, "diet": "vegan", "allergens": [], "cautions": ["pregnancy"]},
    {"id": "turmeric", "category": "botanical", "nutrition": None, "caffeineMg": 0, "diet": "vegan", "allergens": [], "cautions": ["medication", "pregnancy"]},
]
