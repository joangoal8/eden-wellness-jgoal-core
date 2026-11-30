"""
Parity of the Python engine (core/domain) with the app's TypeScript planner, the reference.

Fixtures are recorded from the app by scripts/app_parity/record.mts on the backend's own catalog,
so both engines get exactly the same input. Re-record them whenever the app's domain changes.
"""
import json
from pathlib import Path

import pytest

from core.content import library
from core.domain.commitments import change_occurrence, ended_before, occurrences_on, occurs_on
from core.domain.conflicts import conflict_fixes, edit_impact
from core.domain.day_edits import (
    apply_day_edit,
    clear_day_edits,
    effective_minutes,
    has_day_edits,
    is_movable,
    is_shortenable,
    is_skippable,
)
from core.domain.meal_prep import recommend_meal_prep
from core.domain.nutrition import estimate_nutrition, meal_totals, nutrition_gap
from core.domain.planner import plan_week, weekly_metrics
from core.domain.review import adapt_profile_after_review
from core.domain.routine_edits import without_block_every_week, without_work_day_every_week
from core.domain.time import add_days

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


EDITS = json.loads((Path(__file__).parent / "fixtures" / "app_edits_parity.json").read_text(encoding="utf-8"))


def test_day_edits_match_the_app():
    adjustments = {"scheduleOverrides": {"3:cardio": "07:30"}}
    for step in EDITS["steps"]:
        adjustments = apply_day_edit(adjustments, step["day"], step["edit"])
        assert (diff := first_difference(step["after"], adjustments, step["edit"]["type"])) is None, diff
    for day, expected in EDITS["cleared"].items():
        assert (diff := first_difference(expected, clear_day_edits(adjustments, int(day)), f"cleared[{day}]")) is None, diff
    assert [has_day_edits(adjustments, day) for day in (0, 1, 3, 4)] == EDITS["hasEdits"]


def test_block_lengths_and_what_can_change_match_the_app():
    durations = {"durationOverrides": {"1:learning": 3, "1:focus": 45, "1:strength": 20, "1:batch": 30, "1:meal-lunch": 5}}
    for case in EDITS["durations"]:
        block = case["block"]
        assert effective_minutes(block, durations, 1) == case["effective"], block["id"]
        assert (is_movable(block), is_skippable(block), is_shortenable(block)) == (case["movable"], case["skippable"], case["shortenable"])


def test_repeating_commitments_match_the_app():
    commitments = EDITS["commitments"]
    dates = [add_days("2026-10-25", index) for index in range(150)]
    for item in commitments:
        assert [date for date in dates if occurs_on(item, date)] == EDITS["occurs"][item["id"]], item["id"]
    for date, expected in zip(["2026-11-12", "2026-11-15", "2026-11-19", "2026-12-31"], EDITS["occurrences"]):
        assert (diff := first_difference(expected, occurrences_on(commitments, date), date)) is None, diff
    for case in EDITS["changes"]:
        actual = change_occurrence(commitments, "weekly", "2026-11-19", case["scope"], case["draft"], "new-id")
        assert (diff := first_difference(case["result"], actual, case["scope"])) is None, diff
    assert ended_before(commitments[1], "2026-11-05") is EDITS["endedOnFirstDay"] is None


@pytest.mark.parametrize("case", EDITS["conflicts"], ids=[c["name"] for c in EDITS["conflicts"]])
def test_conflict_fixes_and_edit_previews_match_the_app(case):
    recorded = next(c for c in FIXTURES if c["name"] == case["name"])
    inputs = {
        "profile": recorded["profile"],
        "recipes": RECIPES,
        "adjustments": recorded["adjustments"],
        "supplements": SUPPLEMENTS if recorded["withSupplements"] else [],
    }
    for conflict in case["fixes"]:
        actual = conflict_fixes(inputs, conflict["date"], conflict["blockId"])
        assert (diff := first_difference(conflict["fixes"], actual, f"{conflict['date']}:{conflict['blockId']}")) is None, diff
    for preview in case["impacts"]:
        actual = edit_impact(inputs, preview["date"], preview["edits"])
        assert (diff := first_difference(preview["impact"], actual, f"impact {preview['date']}")) is None, diff


def test_removing_every_week_matches_the_app():
    every_week = EDITS["everyWeek"]
    for case in every_week["blocks"]:
        actual = without_block_every_week(every_week["profile"], case["block"], case["day"])
        assert (diff := first_difference(case["result"], actual, case["block"]["id"])) is None, diff
    assert first_difference(every_week["workDay"], without_work_day_every_week(every_week["profile"], 1)) is None
