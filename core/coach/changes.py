"""Applying a proposed change to a week's adjustments (as the app's packages/contracts/src/changes.ts)."""
from core.domain.time import monday_of, parse_iso_date


def day_index_of(date: str) -> int:
    """Monday is 0."""
    return (parse_iso_date(date) - parse_iso_date(monday_of(date))).days


def apply_change(adjustments: dict, change: dict) -> dict:
    """Pure, so the server validates a proposal with the same logic the app later applies."""
    from core.domain.day_edits import apply_day_edit

    day = day_index_of(change["date"])
    kind = change["type"]
    if kind == "set_light_day":
        return {**adjustments, "lightDays": list(dict.fromkeys([*adjustments.get("lightDays", []), day]))}
    if kind == "move_block":
        overrides = {**adjustments.get("scheduleOverrides", {}), f"{day}:{change['blockId']}": change["time"]}
        return {**adjustments, "scheduleOverrides": overrides}
    if kind == "swap_meal":
        choices = {**adjustments.get("mealChoices", {}), f"{day}:{change['slot']}": change["recipeId"]}
        return {**adjustments, "mealChoices": choices}
    if kind == "set_duration":
        return apply_day_edit(adjustments, day, {"type": "set_duration", "blockId": change["blockId"], "minutes": change["minutes"]})
    if kind == "skip_block":
        return apply_day_edit(adjustments, day, {"type": "skip_block", "blockId": change["blockId"]})
    if kind == "extend_time":
        return apply_day_edit(adjustments, day, {"type": "extend_time", "minutes": change["minutes"]})
    raise ValueError(f"Unknown change: {kind}")
