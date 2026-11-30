"""Ways to resolve a time conflict, each checked by re-planning the day (as @eden/domain conflicts.ts)."""
import math

from core.domain.day_edits import SHORTEST_USEFUL, apply_day_edit, is_shortenable, is_skippable
from core.domain.planner import plan_day_of
from core.domain.time import day_of_week

# Conflicts about time, which a person can resolve. Blocks held back for safety are not conflicts
TIME_CONFLICTS = {"over_daily_capacity", "no_continuous_gap", "override_conflict"}
MAX_EXTRA_MINUTES = 60
EXTRA_STEP = 5
# Lengths tried for the conflicting block when sharing a cut, so the search stays fast
SHARE_STEP = 5


def _shortest(block: dict) -> float:
    return SHORTEST_USEFUL.get(block["kind"], math.inf)


def _longest_that_works(low: float, high: float, works) -> float | None:
    """The largest value in [low, high] that passes, for a test that a shorter length passes whenever a longer one does."""
    if low > high or not works(low):
        return None
    while low < high:
        middle = math.ceil((low + high) / 2)
        if works(middle):
            low = middle
        else:
            high = middle - 1
    return low


def _plan(inputs: dict, date: str, adjustments: dict) -> dict:
    return plan_day_of(inputs["profile"], inputs["recipes"], date, adjustments, inputs.get("supplements"))


def conflict_fixes(inputs: dict, date: str, block_id: str) -> list[dict]:
    """
    The ways to fit `block_id` on `date`, keeping as much of everything as possible: the block gets placed and
    nothing placed before is pushed out. Empty when it is not a time conflict. `inputs` holds the planner's
    `profile`, `recipes`, `adjustments` and `supplements`.
    """
    day = day_of_week(date)
    base_adjustments = inputs.get("adjustments") or {}
    base = _plan(inputs, date, base_adjustments)
    target = next((block for block in base["unplaced"] if block["id"] == block_id), None)
    if not target or target["reason"]["code"] not in TIME_CONFLICTS:
        return []

    placed_before = [block["id"] for block in base["blocks"]]

    def resolves(edits: list[dict]) -> bool:
        adjustments = base_adjustments
        for edit in edits:
            adjustments = apply_day_edit(adjustments, day, edit)
        placed = {block["id"] for block in _plan(inputs, date, adjustments)["blocks"]}
        return block_id in placed and all(item in placed for item in placed_before)

    def duration(block: dict, minutes: float) -> dict:
        return {"type": "set_duration", "blockId": block["id"], "minutes": minutes}

    def change(block: dict, to: float) -> dict:
        return {"blockId": block["id"], "kind": block["kind"], "from": block["minutes"], "to": to}

    flexible = [block for block in base["blocks"] if block["id"] != block_id and is_shortenable(block)]
    fixes = []

    def room_for(minutes: float) -> dict | None:
        """Shorten another block just enough for this one at `minutes`; None when no single block can give that room."""
        extra = [duration(target, minutes)] if minutes < target["minutes"] else []
        options = []
        for other in flexible:
            kept = _longest_that_works(_shortest(other), other["minutes"] - 1, lambda m, other=other: resolves([*extra, duration(other, m)]))
            if kept is not None:
                options.append({"other": other, "kept": kept})
        # Prefer the block that loses the least
        options.sort(key=lambda option: option["other"]["minutes"] - option["kept"])
        return options[0] if options else None

    # 1. Shorten the block itself, keeping as much of it as fits
    if is_shortenable(target):
        kept = _longest_that_works(_shortest(target), target["minutes"] - 1, lambda m: resolves([duration(target, m)]))
        if kept is not None:
            fixes.append({"kind": "shorten", "edits": [duration(target, kept)], "durations": [change(target, kept)], "extraMinutes": 0})

    # 2. Keep the block whole and make room by shortening another one
    whole = room_for(target["minutes"])
    if whole:
        fixes.append({
            "kind": "make_room",
            "edits": [duration(whole["other"], whole["kept"])],
            "durations": [change(whole["other"], whole["kept"])],
            "extraMinutes": 0,
        })

    # 3. Shorten both, splitting the cut so each loses a similar share of its length
    if is_shortenable(target) and flexible:
        splits = []
        minutes = target["minutes"] - SHARE_STEP
        while minutes >= _shortest(target):
            shared = room_for(minutes)
            if shared:
                other, kept = shared["other"], shared["kept"]
                imbalance = abs((target["minutes"] - minutes) / target["minutes"] - (other["minutes"] - kept) / other["minutes"])
                splits.append({"minutes": minutes, **shared, "imbalance": imbalance})
            minutes -= SHARE_STEP
        splits.sort(key=lambda split: (split["imbalance"], -split["minutes"]))
        if splits:
            best = splits[0]
            fixes.append({
                "kind": "share",
                "edits": [duration(target, best["minutes"]), duration(best["other"], best["kept"])],
                "durations": [change(target, best["minutes"]), change(best["other"], best["kept"])],
                "extraMinutes": 0,
            })

    # 4. Give the day more personal time, when the limit is the person's own budget rather than the calendar
    if target["reason"]["code"] == "over_daily_capacity":
        for extra in range(EXTRA_STEP, MAX_EXTRA_MINUTES + 1, EXTRA_STEP):
            edits = [{"type": "extend_time", "minutes": extra}]
            if resolves(edits):
                fixes.append({"kind": "extend_time", "edits": edits, "durations": [], "extraMinutes": extra})
                break

    # 5. Leave it for today
    if is_skippable(target):
        fixes.append({"kind": "skip", "edits": [{"type": "skip_block", "blockId": block_id}], "durations": [], "extraMinutes": 0})
    return fixes


def edit_impact(inputs: dict, date: str, edits: list[dict]) -> dict:
    """What a set of edits does to a day: the blocks that move and the ones that no longer fit. A preview, before saving."""
    day_index = day_of_week(date)
    base_adjustments = inputs.get("adjustments") or {}
    before = _plan(inputs, date, base_adjustments)
    adjustments = base_adjustments
    for edit in edits:
        adjustments = apply_day_edit(adjustments, day_index, edit)
    day = _plan(inputs, date, adjustments)
    previous = {block["id"]: block["start"] for block in before["blocks"]}
    was_unplaced = {block["id"] for block in before["unplaced"]}
    return {
        "day": day,
        "moved": [
            {"block": block, "from": previous[block["id"]]}
            for block in day["blocks"]
            if block["id"] in previous and previous[block["id"]] != block["start"]
        ],
        "noLongerFits": [block for block in day["unplaced"] if block["id"] not in was_unplaced],
    }
