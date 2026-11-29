"""
Parity of the Python engine (core/domain) with the app's TypeScript planner, the reference.

Fixtures are recorded from the app by scripts/app_parity/record.mts on the backend's own catalog,
so both engines get exactly the same input. Re-record them whenever the app's domain changes.
"""
import json
from pathlib import Path

import pytest

from core.content import library
from core.domain.meal_prep import recommend_meal_prep
from core.domain.nutrition import estimate_nutrition, meal_totals, nutrition_gap
from core.domain.planner import plan_week, weekly_metrics
from core.domain.review import adapt_profile_after_review

FIXTURES = json.loads((Path(__file__).parent / "fixtures" / "app_planner_parity.json").read_text(encoding="utf-8"))
RECIPES = list(library.recipes().values())
SUPPLEMENTS = list(library.supplements().values())


def first_difference(expected, actual, path="") -> str | None:
    """Path and values of the first mismatch, comparing numbers by value (JSON has no int/float split)."""
    if isinstance(expected, dict) and isinstance(actual, dict):
        for key in sorted(set(expected) | set(actual)):
            if key not in actual or key not in expected:
                return f"{path}.{key}: missing in {'python' if key not in actual else 'app'}"
            found = first_difference(expected[key], actual[key], f"{path}.{key}")
            if found:
                return found
        return None
    if isinstance(expected, list) and isinstance(actual, list):
        if len(expected) != len(actual):
            return f"{path}: {len(expected)} items in app, {len(actual)} in python"
        for i, (e, a) in enumerate(zip(expected, actual)):
            found = first_difference(e, a, f"{path}[{i}]")
            if found:
                return found
        return None
    same = expected == actual and type(expected) is not bool and type(actual) is not bool or expected is actual
    return None if same else f"{path}: app {expected!r}, python {actual!r}"


def test_fixtures_were_recorded_on_the_current_catalog():
    planned = {m["recipeId"] for c in FIXTURES for d in c["expected"]["week"]["days"] for m in d["meals"] if m["recipeId"]}
    assert planned <= set(library.recipes())
    assert len(FIXTURES) >= 30


@pytest.mark.parametrize("case", FIXTURES, ids=[c["name"] for c in FIXTURES])
def test_plan_matches_the_app(case):
    expected = case["expected"]
    week = plan_week(
        case["profile"], RECIPES, case["date"], case["adjustments"], SUPPLEMENTS if case["withSupplements"] else [],
    )
    assert (diff := first_difference(expected["week"], week)) is None, diff

    first_day = week["days"][0]["date"]
    checks = {
        "metrics": weekly_metrics(week),
        "completedMetrics": weekly_metrics(week, lambda day, block_id: day == first_day or block_id == "cardio"),
        "estimate": estimate_nutrition(case["profile"]),
        "totals": [meal_totals(day, library.recipes()) for day in week["days"]],
        "gaps": [nutrition_gap(day, case["profile"], library.recipes()) for day in week["days"]],
        "mealPrep": recommend_meal_prep(case["profile"]),
        "review": {d: adapt_profile_after_review(case["profile"], d) for d in ("simplify", "maintain", "grow")},
    }
    for name, actual in checks.items():
        assert (diff := first_difference(expected[name], actual, name)) is None, diff
