"""
Weekly planner (as @eden/domain planner.ts).

Pure and deterministic: the same input always yields the same week, on device or on server.
"""
from core.domain.commitments import occurrences_on
from core.domain.compose import compose_meal
from core.domain.day_edits import effective_minutes, extra_minutes_for, is_skipped
from core.domain.fasting import eating_window
from core.domain.intervals import find_slot, free_intervals, is_free, largest_gap
from core.domain.meal_prep import batch_coverage, batch_dishes, batch_recipe_for, batch_session_minutes, is_batch_slot
from core.domain.portions import VALID_PORTIONS, default_slots, meal_targets, planned_meals
from core.domain.recipes import choose_recipe
from core.domain.routines import routine_requests
from core.domain.supplements import active_supplements, schedule_supplements, supplement_totals
from core.domain.time import (
    MINUTES_PER_DAY,
    add_days,
    clock_to_minutes,
    day_of_week,
    minutes_on_plan_day,
    monday_of,
    number_label,
)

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


def _work_window(profile: dict, adjustments: dict, day: int, wake: float, bed: float) -> dict | None:
    # The person can change one day's hours, or take the day off, without touching their usual schedule
    hours_by_day = adjustments.get("workHours") or {}
    override = hours_by_day.get(str(day))
    if str(day) in hours_by_day and override is None:
        return None
    if not override and day not in profile["work"]["days"]:
        return None
    hours = override or profile["work"]
    length = (clock_to_minutes(hours["end"]) - clock_to_minutes(hours["start"]) + MINUTES_PER_DAY) % MINUTES_PER_DAY
    if length == 0:
        return None
    start = minutes_on_plan_day(hours["start"], wake)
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


def _schedule_meals(builder, inputs, week_start, day, wake, bed, work, intake, events) -> tuple[list[dict], list[dict]]:
    profile, recipes, adjustments = inputs["profile"], inputs["recipes"], inputs["adjustments"]
    meal_choices = adjustments.get("mealChoices") or {}
    valid_work = work if work and work["valid"] else None
    meal_windows, breaks, packed_prep = [], [], []
    fasting = eating_window(profile, day, wake)
    if fasting["kind"] == "needs_review":
        builder.notices.append({"code": "fasting_needs_review"})
    planned = planned_meals(profile, day, wake, adjustments)
    day_slots = [meal["slot"] for meal in planned]
    slots = ["breakfast", "lunch", "snack", "dinner"] if profile["meals"]["snackEnabled"] else ["breakfast", "lunch", "dinner"]
    # What the eating window leaves out; meals the person skipped by hand are theirs to know about
    window_slots = [meal["slot"] for meal in planned_meals(profile, day, wake)]
    skipped = [slot for slot in slots if slot not in window_slots]

    for meal in planned:
        slot, preferred = meal["slot"], meal["time"]
        # A meal the person swapped is cooked fresh that day, even when the rest comes from a batch session
        coverage = batch_coverage(profile, day) if is_batch_slot(slot) and not meal_choices.get(f"{day}:{slot}") else None
        if coverage and is_batch_slot(slot):
            recipe = batch_recipe_for(recipes, profile, slot, add_days(week_start, day), coverage)
        else:
            recipe = choose_recipe(recipes, profile, day, slot, week_start, adjustments, meal_targets(profile, slot, day_slots, intake))

        def layout_at(target: float, slot=slot, recipe=recipe, coverage=coverage) -> dict:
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
            cook = 0 if coverage else (recipe["activeMinutes"] if recipe else 0) + (
                composition["side"]["recipe"]["activeMinutes"] if composition["side"] else 0
            )
            start = target if in_work else target - cook
            planned_window = (SNACK_EAT_MINUTES if slot == "snack" else profile["work"]["lunchBreakMinutes"]) if in_work else cook + eat
            end = min(start + planned_window, valid_work["end"]) if in_work else start + planned_window
            return {"target": target, "in_work": in_work, "packed": packed, "eat": eat, "composition": composition,
                    "cook": cook, "start": start, "end": end}

        # The person's own commitments come first: a meal that would overlap one starts right after it instead
        layout = layout_at(preferred)
        for event in events:
            if layout["start"] < event["end"] and layout["end"] > event["start"]:
                layout = layout_at(event["end"] + (layout["target"] - layout["start"]))
        target, in_work, packed, eat = layout["target"], layout["in_work"], layout["packed"], layout["eat"]
        composition, cook, start, end = layout["composition"], layout["cook"], layout["start"], layout["end"]
        portion = composition["portion"]
        side = (
            {"recipeId": composition["side"]["recipe"]["id"], "portion": composition["side"]["portion"]}
            if composition["side"] else None
        )

        if target >= bed:
            builder.reject(_meal_block("meal", slot, recipe, portion, cook + eat, side), {"code": "meal_during_sleep"})
            continue

        window_minutes = end - start
        cook_now = 0 if packed else cook
        needed = cook_now + eat

        clashes_with_work = valid_work is not None and not in_work and start < valid_work["end"] and end > valid_work["start"]
        clashes_with_event = any(start < event["end"] and end > event["start"] for event in events)
        if start < wake:
            builder.reject(_meal_block("meal", slot, recipe, portion, needed, side), {"code": "prep_before_wake"})
            continue
        if needed > window_minutes:
            builder.reject(
                _meal_block("meal", slot, recipe, portion, needed, side),
                {"code": "meal_window_too_short", "neededMinutes": needed, "windowMinutes": window_minutes},
            )
            continue
        if end > bed or not is_free(meal_windows, start, end) or clashes_with_work or clashes_with_event:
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


def _schedule_events(builder, profile: dict, adjustments: dict, date: str, day: int, wake: float) -> list[dict]:
    """
    Reserves the person's own commitments first, one-off and repeating, so everything else is planned around them.
    Sorted by start.
    """
    events = [event for event in adjustments.get("events") or [] if event["day"] == day]
    intervals = []
    for event in [*events, *occurrences_on(profile.get("commitments") or [], date)]:
        start = minutes_on_plan_day(event["start"], wake)
        end = start + (clock_to_minutes(event["end"]) - clock_to_minutes(event["start"]) + MINUTES_PER_DAY) % MINUTES_PER_DAY
        builder.reserved.append({"start": start, "end": end})
        builder.timeline.append({"id": f"event-{event['id']}", "kind": "event", "start": start, "end": end, "event": event})
        intervals.append({"start": start, "end": end})
    return sorted(intervals, key=lambda interval: interval["start"])


def _schedule_work(builder, profile: dict, adjustments: dict, day: int, wake: float, work: dict, breaks: list[dict]) -> float:
    """
    Reserves the workday. When the person planned their work for the day, their tasks fill it; otherwise Eden only
    suggests a focus block, at the start of the day or from the time the person chose, for as long as they chose.
    """
    builder.reserved.append({"start": work["start"], "end": work["end"]})
    tasks = (adjustments.get("workTasks") or {}).get(str(day)) or []
    if tasks:
        _schedule_work_tasks(builder, tasks, wake, work, breaks)
    else:
        _schedule_focus(builder, profile, adjustments, day, wake, work, breaks)
    return work["end"] - work["start"] - sum(b["end"] - b["start"] for b in breaks)


def _schedule_work_tasks(builder, tasks: list[dict], wake: float, work: dict, breaks: list[dict]) -> None:
    """
    The person's own work plan: tasks with a time go there, the rest fill the free work time in their order. A task
    that does not fit is reported rather than cut, and the time left over is plain work time.
    """
    taken = list(breaks)

    def block(task: dict) -> dict:
        return {"id": f"task-{task['id']}", "kind": "task", "minutes": task["minutes"], "title": task["title"], "taskKind": task["kind"]}

    for task in [item for item in tasks if item.get("start")]:
        start = minutes_on_plan_day(task["start"], wake)
        end = start + task["minutes"]
        if start >= work["start"] and end <= work["end"] and is_free(taken, start, end):
            builder.place(block(task), start)
            taken.append({"start": start, "end": end})
        else:
            builder.reject(block(task), {"code": "override_conflict", "requestedTime": task["start"]})
    for task in [item for item in tasks if not item.get("start")]:
        gap = next((free for free in free_intervals(taken, work["start"], work["end"]) if free["end"] - free["start"] >= task["minutes"]), None)
        if gap:
            builder.place(block(task), gap["start"])
            taken.append({"start": gap["start"], "end": gap["start"] + task["minutes"]})
        else:
            builder.reject(block(task), {
                "code": "no_continuous_gap",
                "neededMinutes": task["minutes"],
                "largestGapMinutes": largest_gap(taken, work["start"], work["end"]),
            })
    for gap in free_intervals(taken, work["start"], work["end"]):
        builder.annotate(f"work-{number_label(gap['start'])}", "work", gap["start"], gap["end"])


def _schedule_focus(builder, profile: dict, adjustments: dict, day: int, wake: float, work: dict, breaks: list[dict]) -> None:
    """Eden's default suggestion for a workday the person has not planned: one block of focus time."""
    focus = profile["routines"]["focus"]
    focus_block = {"id": "focus", "kind": "focus", "minutes": focus["minutes"]}
    planned = day in focus["days"] and not is_skipped(adjustments, day, "focus")
    focus_remaining = effective_minutes(focus_block, adjustments, day) if planned else 0
    chosen_start = (adjustments.get("scheduleOverrides") or {}).get(f"{day}:focus")
    focus_from = minutes_on_plan_day(chosen_start, wake) if chosen_start else work["start"]
    focus_part = 0
    for gap in free_intervals(breaks, work["start"], work["end"]):
        cursor = gap["start"]
        if focus_remaining > 0 and focus_from < gap["end"]:
            begin = max(cursor, focus_from)
            if begin > cursor:
                builder.annotate(f"work-{number_label(cursor)}", "work", cursor, begin)
            minutes = min(focus_remaining, gap["end"] - begin)
            builder.place({"id": "focus" if focus_part == 0 else f"focus-{focus_part}", "kind": "focus", "minutes": minutes}, begin)
            cursor = begin + minutes
            focus_remaining -= minutes
            focus_part += 1
        if cursor < gap["end"]:
            builder.annotate(f"work-{number_label(cursor)}", "work", cursor, gap["end"])


def _place_at_chosen_time(builder, adjustments: dict, day: int, block: dict, wake: float, bed: float) -> bool:
    """
    Places a block at the time the person chose for it that day, or rejects it saying that time is taken.
    Returns False when no time was chosen, so the caller places it as usual.
    """
    chosen = (adjustments.get("scheduleOverrides") or {}).get(f"{day}:{block['id']}")
    if not chosen:
        return False
    start = minutes_on_plan_day(chosen, wake)
    if start + block["minutes"] > bed or not is_free(builder.reserved, start, start + block["minutes"]):
        builder.reject(block, {"code": "override_conflict", "requestedTime": chosen})
    else:
        builder.place(block, start)
    return True


def _schedule_batch_session(builder, inputs, date: str, day: int, wake, bed, work) -> None:
    profile, recipes = inputs["profile"], inputs["recipes"]
    dishes = batch_dishes(recipes, profile, date, day, inputs["adjustments"], inputs["supplements"])
    minutes = batch_session_minutes(dishes, recipes)
    if minutes == 0:
        return
    block = {"id": "batch", "kind": "cook", "minutes": minutes, "batch": dishes, "evidenceId": "storage"}
    if _place_at_chosen_time(builder, inputs["adjustments"], day, block, wake, bed):
        return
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
    capacity = min((capacity_list[day] if day < len(capacity_list) else 0) + extra_minutes_for(adjustments, day), physical)
    if profile["preferredWindow"] == "morning":
        preferred = wake + MORNING_PREFERENCE
    elif work and work["valid"]:
        preferred = work["end"] + AFTER_WORK_BUFFER
    else:
        preferred = wake + DEFAULT_PREFERENCE
    used = 0

    for request in routine_requests(profile, day, is_light):
        if is_skipped(adjustments, day, request["block"]["id"]):
            continue
        blocked_by = request["blockedBy"]
        block = {**request["block"], "minutes": effective_minutes(request["block"], adjustments, day)}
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

    work = _work_window(profile, adjustments, day, wake, bed)
    if work and not work["valid"]:
        builder.notices.append({"code": "work_crosses_sleep"})

    active = active_supplements(profile, inputs["supplements"], day)
    intake = supplement_totals(active)
    events = _schedule_events(builder, profile, adjustments, add_days(week_start, day), day, wake)
    breaks, packed_prep = _schedule_meals(builder, inputs, week_start, day, wake, bed, work, intake, events)
    # Focus time goes around meals and commitments inside the workday
    work_minutes = _schedule_work(builder, profile, adjustments, day, wake, work, [*breaks, *events]) if work and work["valid"] else 0

    prep = profile["meals"]["prep"]
    if prep["style"] == "batch" and day in prep["days"]:
        _schedule_batch_session(builder, inputs, add_days(week_start, day), day, wake, bed, work)

    for item in packed_prep:
        block = {**_meal_block("cook", item["slot"], item["recipe"], item["portion"], item["minutes"], item["side"]), "id": f"packed-{item['slot']}"}
        if _place_at_chosen_time(builder, adjustments, day, block, wake, bed):
            continue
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


def plan_day_of(
    profile: dict,
    recipes: list[dict],
    date: str,
    adjustments: dict | None = None,
    supplements: list[dict] | None = None,
) -> dict:
    """One day of the week containing `date`; days are independent, so this equals that day of `plan_week`."""
    inputs = {"profile": profile, "recipes": recipes, "adjustments": adjustments or {}, "supplements": supplements or []}
    return _plan_day(inputs, monday_of(date), day_of_week(date))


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
