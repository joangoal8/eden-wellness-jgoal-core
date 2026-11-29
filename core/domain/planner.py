"""
Weekly planner (as @eden/domain planner.ts).

Pure and deterministic: the same input always yields the same week, on device or on server.
"""
from core.domain.compose import compose_meal
from core.domain.fasting import eating_window
from core.domain.intervals import find_slot, free_intervals, is_free, largest_gap
from core.domain.meal_prep import batch_coverage, batch_dishes, batch_recipe_for, batch_session_minutes, is_batch_slot
from core.domain.portions import VALID_PORTIONS, default_slots, meal_targets, planned_meals
from core.domain.recipes import choose_recipe
from core.domain.routines import routine_requests
from core.domain.supplements import active_supplements, schedule_supplements, supplement_totals
from core.domain.time import MINUTES_PER_DAY, add_days, clock_to_minutes, minutes_on_plan_day, monday_of, number_label

SNACK_EAT_MINUTES = 15
AFTER_WAKE_BUFFER = 10
BEFORE_BED_BUFFER = 20
AFTER_WORK_BUFFER = 15
MORNING_PREFERENCE = 15
DEFAULT_PREFERENCE = 90
AEROBIC_WEIGHT = {"light": 0, "moderate": 1, "vigorous": 2}


class _DayBuilder:
    """Mutable state for a single day while it is being scheduled."""

    def __init__(self) -> None:
        self.blocks: list[dict] = []
        self.unplaced: list[dict] = []
        self.timeline: list[dict] = []
        self.reserved: list[dict] = []
        self.meals: list[dict] = []
        self.notices: list[dict] = []

    def place(self, block: dict, start: float) -> None:
        scheduled = {**block, "start": start, "end": start + block["minutes"]}
        self.blocks.append(scheduled)
        self.timeline.append({"id": block["id"], "kind": block["kind"], "start": start, "end": scheduled["end"], "block": scheduled})
        self.reserved.append({"start": start, "end": scheduled["end"]})

    def reject(self, block: dict, reason: dict) -> None:
        self.unplaced.append({**block, "reason": reason})

    def annotate(self, entry_id: str, kind: str, start: float, end: float) -> None:
        self.timeline.append({"id": entry_id, "kind": kind, "start": start, "end": end})


def _work_window(profile: dict, day: int, wake: float, bed: float) -> dict | None:
    work = profile["work"]
    if day not in work["days"]:
        return None
    length = (clock_to_minutes(work["end"]) - clock_to_minutes(work["start"]) + MINUTES_PER_DAY) % MINUTES_PER_DAY
    if length == 0:
        return None
    start = minutes_on_plan_day(work["start"], wake)
    end = start + length
    return {"start": start, "end": end, "valid": start >= wake and end <= bed}


def _meal_block(kind: str, slot: str, recipe: dict | None, portion: float, minutes: float, side: dict | None) -> dict:
    block = {
        "id": f"{kind}-{slot}",
        "kind": kind,
        "minutes": minutes,
        "mealSlot": slot,
        "recipeId": recipe["id"] if recipe else None,
        "portion": portion,
        "evidenceId": "diet",
    }
    if side:
        block["side"] = side
    return block


def _chosen_portion(adjustments: dict, day: int, slot: str) -> float | None:
    portion = (adjustments.get("mealPortions") or {}).get(f"{day}:{slot}")
    return portion if portion is not None and portion in VALID_PORTIONS else None


def _schedule_meals(builder, inputs, week_start, day, wake, bed, work, intake) -> tuple[list[dict], list[dict]]:
    profile, recipes, adjustments = inputs["profile"], inputs["recipes"], inputs["adjustments"]
    meal_choices = adjustments.get("mealChoices") or {}
    valid_work = work if work and work["valid"] else None
    meal_windows, breaks, packed_prep = [], [], []
    fasting = eating_window(profile, day, wake)
    if fasting["kind"] == "needs_review":
        builder.notices.append({"code": "fasting_needs_review"})
    planned = planned_meals(profile, day, wake)
    day_slots = [meal["slot"] for meal in planned]
    slots = ["breakfast", "lunch", "snack", "dinner"] if profile["meals"]["snackEnabled"] else ["breakfast", "lunch", "dinner"]
    skipped = [slot for slot in slots if slot not in day_slots]

    for meal in planned:
        slot, target = meal["slot"], meal["time"]
        # A meal the person swapped is cooked fresh that day, even when the rest comes from a batch session
        coverage = batch_coverage(profile, day) if is_batch_slot(slot) and not meal_choices.get(f"{day}:{slot}") else None
        if coverage and is_batch_slot(slot):
            recipe = batch_recipe_for(recipes, profile, slot, add_days(week_start, day), coverage)
        else:
            recipe = choose_recipe(recipes, profile, day, slot, week_start, adjustments, meal_targets(profile, slot, day_slots, intake))
        in_work = valid_work is not None and valid_work["start"] <= target < valid_work["end"]
        packed = in_work and (coverage is not None or profile["meals"]["lunchPrep"] == "packed" or slot == "snack")
        eat = SNACK_EAT_MINUTES if slot == "snack" else profile["meals"]["eatMinutes"]
        # A second dish only gets the cooking time the main dish leaves: in the work break, or before the meal
        main_minutes = 0 if coverage else (recipe["activeMinutes"] if recipe else 0)
        if packed:
            break_minutes = None
        elif in_work:
            break_minutes = profile["work"]["lunchBreakMinutes"] - eat - main_minutes
        else:
            break_minutes = target - wake - main_minutes
        # Batch meals are sized for a regular day so they match what the session cooked
        composition = compose_meal(
            recipes, profile, slot, default_slots(profile) if coverage else day_slots, recipe,
            chosen_portion=_chosen_portion(adjustments, day, slot), max_side_minutes=break_minutes, supplements=intake,
        )
        portion = composition["portion"]
        side = (
            {"recipeId": composition["side"]["recipe"]["id"], "portion": composition["side"]["portion"]}
            if composition["side"] else None
        )
        cook = 0 if coverage else (recipe["activeMinutes"] if recipe else 0) + (
            composition["side"]["recipe"]["activeMinutes"] if composition["side"] else 0
        )

        if target >= bed:
            builder.reject(_meal_block("meal", slot, recipe, portion, cook + eat, side), {"code": "meal_during_sleep"})
            continue

        start = target if in_work else target - cook
        planned_window = (SNACK_EAT_MINUTES if slot == "snack" else profile["work"]["lunchBreakMinutes"]) if in_work else cook + eat
        end = min(start + planned_window, valid_work["end"]) if in_work else start + planned_window
        window_minutes = end - start
        cook_now = 0 if packed else cook
        needed = cook_now + eat

        clashes_with_work = valid_work is not None and not in_work and start < valid_work["end"] and end > valid_work["start"]
        if start < wake:
            builder.reject(_meal_block("meal", slot, recipe, portion, needed, side), {"code": "prep_before_wake"})
            continue
        if needed > window_minutes:
            builder.reject(
                _meal_block("meal", slot, recipe, portion, needed, side),
                {"code": "meal_window_too_short", "neededMinutes": needed, "windowMinutes": window_minutes},
            )
            continue
        if end > bed or not is_free(meal_windows, start, end) or clashes_with_work:
            builder.reject(_meal_block("meal", slot, recipe, portion, needed, side), {"code": "meal_overlap"})
            continue

        meal_windows.append({"start": start, "end": end})
        if in_work:
            breaks.append({"start": start, "end": end})
        day_meal = {"slot": slot, "recipeId": recipe["id"] if recipe else None, "portion": portion, "packed": packed}
        if side:
            day_meal["side"] = side
        if coverage:
            day_meal["batch"] = {"sessionDay": coverage["sessionDay"], "frozen": coverage["frozen"]}
        builder.meals.append(day_meal)
        builder.reserved.append({"start": start, "end": end})
        if cook_now > 0:
            builder.place(_meal_block("cook", slot, recipe, portion, cook_now, side), start)
        served = start + cook_now
        builder.place(_meal_block("meal", slot, recipe, portion, eat, side), served)
        if end > served + eat:
            builder.annotate(f"pause-{slot}", "pause", served + eat, end)
        if packed and recipe and cook > 0:
            packed_prep.append({"slot": slot, "recipe": recipe, "portion": portion, "side": side, "minutes": cook})
        if not recipe:
            builder.notices.append({"code": "no_compatible_recipe", "slot": slot, "dueToAllergens": len(profile["allergens"]) > 0})

    if fasting["kind"] == "active":
        builder.notices.append({
            "code": "eating_window",
            "firstMeal": profile["fasting"]["firstMeal"],
            "lastMeal": profile["fasting"]["lastMeal"],
            "skipped": skipped,
        })
    return breaks, packed_prep


def _schedule_work(builder, profile: dict, day: int, work: dict, breaks: list[dict]) -> float:
    builder.reserved.append({"start": work["start"], "end": work["end"]})
    focus = profile["routines"]["focus"]
    focus_remaining = focus["minutes"] if day in focus["days"] else 0
    focus_part = 0
    for gap in free_intervals(breaks, work["start"], work["end"]):
        cursor = gap["start"]
        if focus_remaining > 0:
            minutes = min(focus_remaining, gap["end"] - cursor)
            builder.place({"id": "focus" if focus_part == 0 else f"focus-{focus_part}", "kind": "focus", "minutes": minutes}, cursor)
            cursor += minutes
            focus_remaining -= minutes
            focus_part += 1
        if cursor < gap["end"]:
            builder.annotate(f"work-{number_label(cursor)}", "work", cursor, gap["end"])
    return work["end"] - work["start"] - sum(b["end"] - b["start"] for b in breaks)


def _schedule_batch_session(builder, inputs, date: str, day: int, wake, bed, work) -> None:
    profile, recipes = inputs["profile"], inputs["recipes"]
    dishes = batch_dishes(recipes, profile, date, day, inputs["adjustments"], inputs["supplements"])
    minutes = batch_session_minutes(dishes, recipes)
    if minutes == 0:
        return
    block = {"id": "batch", "kind": "cook", "minutes": minutes, "batch": dishes, "evidenceId": "storage"}
    # On a day off the session runs in the morning, before the first meal it covers; on a work day, after work
    preferred = work["end"] + AFTER_WORK_BUFFER if work and work["valid"] else wake + DEFAULT_PREFERENCE
    latest = bed - BEFORE_BED_BUFFER
    start = find_slot(builder.reserved, wake + AFTER_WAKE_BUFFER, latest, minutes, preferred)
    if start is None:
        builder.reject(block, {
            "code": "no_continuous_gap",
            "neededMinutes": minutes,
            "largestGapMinutes": largest_gap(builder.reserved, wake, latest),
        })
    else:
        builder.place(block, start)


def _schedule_routines(builder, inputs, day: int, wake, bed, work, is_light: bool) -> tuple[float, float]:
    profile, adjustments = inputs["profile"], inputs["adjustments"]
    overrides = adjustments.get("scheduleOverrides") or {}
    earliest = wake + AFTER_WAKE_BUFFER
    latest = bed - BEFORE_BED_BUFFER
    physical = sum(gap["end"] - gap["start"] for gap in free_intervals(builder.reserved, wake, bed))
    capacity_list = profile["dailyCapacity"]
    capacity = min(capacity_list[day] if day < len(capacity_list) else 0, physical)
    if profile["preferredWindow"] == "morning":
        preferred = wake + MORNING_PREFERENCE
    elif work and work["valid"]:
        preferred = work["end"] + AFTER_WORK_BUFFER
    else:
        preferred = wake + DEFAULT_PREFERENCE
    used = 0

    for request in routine_requests(profile, day, is_light):
        block, blocked_by = request["block"], request["blockedBy"]
        if blocked_by:
            builder.reject(block, blocked_by)
            continue
        if used + block["minutes"] > capacity:
            builder.reject(block, {
                "code": "over_daily_capacity",
                "neededMinutes": block["minutes"],
                "remainingMinutes": max(0, capacity - used),
            })
            continue
        override = overrides.get(f"{day}:{block['id']}")
        if override:
            exact = minutes_on_plan_day(override, wake)
            if exact + block["minutes"] > bed or not is_free(builder.reserved, exact, exact + block["minutes"]):
                builder.reject(block, {"code": "override_conflict", "requestedTime": override})
                continue
            start = exact
        else:
            start = find_slot(builder.reserved, earliest, latest, block["minutes"], preferred)
        if start is None:
            builder.reject(block, {
                "code": "no_continuous_gap",
                "neededMinutes": block["minutes"],
                "largestGapMinutes": largest_gap(builder.reserved, wake, latest),
            })
            continue
        builder.place(block, start)
        used += block["minutes"]
    return capacity, used


def _supplement_anchors(builder) -> dict:
    """Supplements go with the meal they are taken with, or straight after the day's training."""
    anchors = {}
    for block in builder.blocks:
        if block["kind"] == "meal" and block.get("mealSlot"):
            anchors[block["mealSlot"]] = block["start"]
        if block["kind"] in ("strength", "cardio") and "training" not in anchors:
            anchors["training"] = block["end"]
    return anchors


def _plan_day(inputs: dict, week_start: str, day: int) -> dict:
    profile, adjustments = inputs["profile"], inputs["adjustments"]
    wake = clock_to_minutes(profile["wake"])
    bed = minutes_on_plan_day(profile["bed"], wake + 1)
    next_wake = wake + MINUTES_PER_DAY
    is_light = day in (adjustments.get("lightDays") or [])
    builder = _DayBuilder()

    work = _work_window(profile, day, wake, bed)
    if work and not work["valid"]:
        builder.notices.append({"code": "work_crosses_sleep"})

    active = active_supplements(profile, inputs["supplements"], day)
    intake = supplement_totals(active)
    breaks, packed_prep = _schedule_meals(builder, inputs, week_start, day, wake, bed, work, intake)
    work_minutes = _schedule_work(builder, profile, day, work, breaks) if work and work["valid"] else 0

    prep = profile["meals"]["prep"]
    if prep["style"] == "batch" and day in prep["days"]:
        _schedule_batch_session(builder, inputs, add_days(week_start, day), day, wake, bed, work)

    for item in packed_prep:
        block = {**_meal_block("cook", item["slot"], item["recipe"], item["portion"], item["minutes"], item["side"]), "id": f"packed-{item['slot']}"}
        start = find_slot(builder.reserved, wake, bed, block["minutes"], wake + AFTER_WAKE_BUFFER)
        if start is None:
            builder.reject(block, {"code": "no_packed_prep_slot"})
        else:
            builder.place(block, start)

    capacity, used = _schedule_routines(builder, inputs, day, wake, bed, work, is_light)
    fasting = eating_window(profile, day, wake)
    window = fasting["window"] if fasting["kind"] == "active" else None
    supplements = schedule_supplements(profile, active, _supplement_anchors(builder), wake, bed, window)
    builder.notices.extend(supplements["notices"])

    if next_wake > bed:
        builder.annotate("sleep", "sleep", bed, next_wake)
    for gap in free_intervals(builder.timeline, wake, bed):
        builder.annotate(f"free-{number_label(gap['start'])}", "free", gap["start"], gap["end"])

    return {
        "dayIndex": day,
        "date": add_days(week_start, day),
        "wake": wake,
        "bed": bed,
        "capacityMinutes": capacity,
        "usedMinutes": used,
        "workMinutes": work_minutes,
        "sleepOpportunityHours": (next_wake - bed) / 60,
        "isLight": is_light,
        "blocks": sorted(builder.blocks, key=lambda b: b["start"]),
        "unplaced": builder.unplaced,
        "timeline": sorted(builder.timeline, key=lambda t: (t["start"], t["end"])),
        "meals": builder.meals,
        "supplements": supplements["scheduled"],
        "supplementTotals": intake,
        "notices": builder.notices,
    }


def plan_week(
    profile: dict,
    recipes: list[dict],
    date: str,
    adjustments: dict | None = None,
    supplements: list[dict] | None = None,
) -> dict:
    """
    Plan Monday to Sunday of the week containing `date`.

    `recipes` and `supplements` are the catalog the profile refers to; `adjustments` are the person's
    changes to that week (light days, meal choices and portions, moved blocks).
    """
    inputs = {"profile": profile, "recipes": recipes, "adjustments": adjustments or {}, "supplements": supplements or []}
    week_start = monday_of(date)
    return {"weekStart": week_start, "days": [_plan_day(inputs, week_start, day) for day in range(7)]}


def weekly_metrics(plan: dict, is_completed=None) -> dict:
    """Planned training totals, or completed ones when `is_completed(date, block_id)` is given."""
    blocks = [
        block
        for day in plan["days"]
        for block in day["blocks"]
        if is_completed is None or is_completed(day["date"], block["id"])
    ]
    strength = [b for b in blocks if b["kind"] == "strength"]
    cardio = [b for b in blocks if b["kind"] == "cardio"]
    return {
        "strengthSessions": len(strength),
        "strengthMinutes": sum(b.get("activeMinutes", 0) for b in strength),
        "cardioMinutes": sum(b.get("activeMinutes", 0) for b in cardio),
        # WHO moderate-equivalent minutes: vigorous counts double, light does not count
        "aerobicEquivalentMinutes": sum(b.get("activeMinutes", 0) * AEROBIC_WEIGHT[b.get("intensity") or "light"] for b in cardio),
        "unplacedBlocks": sum(len(day["unplaced"]) for day in plan["days"]),
    }
