"""One-day changes to the plan, made by the person or proposed to them (as @eden/domain dayEdits.ts)."""

# Blocks whose length can be cut for one day, and the shortest each stays useful at. Training keeps its full
# length (a shorter session is a different session), and a batch-cooking session is as long as its dishes.
SHORTEST_USEFUL = {"learning": 5, "connection": 10, "review": 10, "prep": 15, "focus": 15}

# Blocks the person can skip for one day. A batch-cooking session is not: the week's meals depend on it.
SKIPPABLE = {"strength", "cardio", "prep", "learning", "connection", "review", "optional", "focus", "meal"}
MOVABLE_KINDS = {"strength", "cardio", "prep", "learning", "connection", "review", "optional", "focus", "meal"}


def _key(day: int, block_id: str) -> str:
    return f"{day}:{block_id}"


def is_shortenable(block: dict) -> bool:
    return block["kind"] in SHORTEST_USEFUL


def is_movable(block: dict) -> bool:
    """Cooking just before a meal moves with the meal; packed-lunch prep and a batch session can go wherever suits."""
    return block["kind"] in MOVABLE_KINDS or (block["kind"] == "cook" and (block["id"].startswith("packed-") or block["id"] == "batch"))


def is_skippable(block: dict) -> bool:
    return block["kind"] in SKIPPABLE


def apply_day_edit(adjustments: dict, day: int, edit: dict) -> dict:
    """The week's adjustments with one edit applied to `day`. Edits are shaped as the app's DayEdit union."""
    kind = edit["type"]
    if kind == "set_work_tasks":
        return {**adjustments, "workTasks": {**(adjustments.get("workTasks") or {}), str(day): edit["tasks"]}}
    if kind == "move_meal":
        return {**adjustments, "mealTimes": {**(adjustments.get("mealTimes") or {}), _key(day, edit["slot"]): edit["time"]}}
    if kind == "set_work_hours":
        return {**adjustments, "workHours": {**(adjustments.get("workHours") or {}), str(day): edit["hours"]}}
    if kind == "move_block":
        return {**adjustments, "scheduleOverrides": {**(adjustments.get("scheduleOverrides") or {}), _key(day, edit["blockId"]): edit["time"]}}
    if kind == "add_event":
        # Adds the commitment, or replaces the one with the same id
        others = [event for event in adjustments.get("events") or [] if event["id"] != edit["event"]["id"]]
        return {**adjustments, "events": [*others, {**edit["event"], "day": day}]}
    if kind == "remove_event":
        return {**adjustments, "events": [event for event in adjustments.get("events") or [] if event["id"] != edit["eventId"]]}
    if kind == "set_duration":
        return {**adjustments, "durationOverrides": {**(adjustments.get("durationOverrides") or {}), _key(day, edit["blockId"]): edit["minutes"]}}
    if kind == "skip_block":
        skipped = list(dict.fromkeys([*(adjustments.get("skippedBlocks") or []), _key(day, edit["blockId"])]))
        return {**adjustments, "skippedBlocks": skipped}
    if kind == "extend_time":
        return {**adjustments, "extraMinutes": {**(adjustments.get("extraMinutes") or {}), str(day): edit["minutes"]}}
    raise ValueError(f"Unknown day edit: {kind}")


def clear_day_edits(adjustments: dict, day: int) -> dict:
    """
    Undoes the day's changes to what Eden planned (moves, shorter lengths, skips, extra time), leaving other days
    as they were. What the person created themselves (commitments, work tasks) stays: it is removed one by one.
    """
    prefix = f"{day}:"

    def on_other_days(record: dict | None) -> dict:
        return {key: value for key, value in (record or {}).items() if not key.startswith(prefix)}

    return {
        **adjustments,
        "workHours": {key: value for key, value in (adjustments.get("workHours") or {}).items() if key != str(day)},
        "mealTimes": on_other_days(adjustments.get("mealTimes")),
        "scheduleOverrides": on_other_days(adjustments.get("scheduleOverrides")),
        "durationOverrides": on_other_days(adjustments.get("durationOverrides")),
        "skippedBlocks": [entry for entry in adjustments.get("skippedBlocks") or [] if not entry.startswith(prefix)],
        "extraMinutes": {key: value for key, value in (adjustments.get("extraMinutes") or {}).items() if key != str(day)},
    }


def has_day_edits(adjustments: dict, day: int) -> bool:
    prefix = f"{day}:"
    return (
        any(key.startswith(prefix) for key in adjustments.get("scheduleOverrides") or {})
        or any(key.startswith(prefix) for key in adjustments.get("mealTimes") or {})
        or str(day) in (adjustments.get("workHours") or {})
        or any(key.startswith(prefix) for key in adjustments.get("durationOverrides") or {})
        or any(entry.startswith(prefix) for entry in adjustments.get("skippedBlocks") or [])
        or str(day) in (adjustments.get("extraMinutes") or {})
    )


def is_skipped(adjustments: dict, day: int, block_id: str) -> bool:
    return _key(day, block_id) in (adjustments.get("skippedBlocks") or [])


def extra_minutes_for(adjustments: dict, day: int) -> int:
    return (adjustments.get("extraMinutes") or {}).get(str(day), 0)


def effective_minutes(block: dict, adjustments: dict, day: int) -> float:
    """A shortened length only ever shortens, and never below what keeps the block useful."""
    override = (adjustments.get("durationOverrides") or {}).get(_key(day, block["id"]))
    shortest = SHORTEST_USEFUL.get(block["kind"])
    if override is None or shortest is None:
        return block["minutes"]
    return min(block["minutes"], max(shortest, override))
