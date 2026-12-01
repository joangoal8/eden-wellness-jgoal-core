"""Removing a block every week: a change to the profile rather than to one week (as @eden/domain routineEdits.ts)."""

ROUTINES = ("strength", "cardio", "prep", "learning", "connection")


def _without(days: list[int], day: int) -> list[int]:
    return [item for item in days if item != day]


def without_block_every_week(profile: dict, block: dict, day: int) -> dict | None:
    """
    The profile without this block on this weekday, every week: "remove all Mondays". None when the block has no
    weekly setting to change (main meals, the weekly review, cooking that follows a meal), so it can only be
    removed for one day.
    """
    routines = profile["routines"]
    kind = block["kind"]
    if kind in ROUTINES:
        return {**profile, "routines": {**routines, kind: {**routines[kind], "days": _without(routines[kind]["days"], day)}}}
    if kind == "focus":
        return {**profile, "routines": {**routines, "focus": {**routines["focus"], "days": _without(routines["focus"]["days"], day)}}}
    if block["id"] in ("sauna", "cold"):
        practice = block["id"]
        return {**profile, "routines": {**routines, practice: {**routines[practice], "days": _without(routines[practice]["days"], day)}}}
    if block["id"] == "batch":
        meals = profile["meals"]
        days = _without(meals["prep"]["days"], day)
        # With no cooking day left, the person cooks each meal as they go
        prep = {**meals["prep"], "days": days} if days else {"style": "fresh", "days": meals["prep"]["days"]}
        return {**profile, "meals": {**meals, "prep": prep}}
    # A snack is a single setting for every day: removing it for good turns it off
    if kind == "meal" and block.get("mealSlot") == "snack":
        return {**profile, "meals": {**profile["meals"], "snackEnabled": False}}
    return None


def without_work_day_every_week(profile: dict, day: int) -> dict:
    """The profile without work on this weekday, every week."""
    return {**profile, "work": {**profile["work"], "days": _without(profile["work"]["days"], day)}}
