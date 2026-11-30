"""Supplements people already take: accounted for and flagged, never prescribed (as @eden/domain supplements.ts)."""
import math

from core.domain.recipes import fits_diet
from core.domain.time import js_round, minutes_on_plan_day

CAFFEINE_LIMIT_MG = 400  # EFSA's safe daily intake for healthy adults
CAFFEINE_PREGNANCY_LIMIT_MG = 200
CAFFEINE_CUTOFF_HOURS = 8  # Closer than this to bed, caffeine measurably shortens sleep
# The "after waking" moment, and how long Eden suggests waiting before caffeine: a default and a suggestion,
# since the evidence for waiting out the morning cortisol peak is limited
AFTER_WAKE_MINUTES = 60


# Minutes after the last meal of the window still counted as inside it, so a dessert-time shake is not flagged
WINDOW_GRACE_MINUTES = 30


def active_supplements(profile: dict, catalog: list[dict], day: int) -> list[dict]:
    """Every dose taken on this day of a supplement the catalog knows. Unknown ids are ignored, not guessed at."""
    active = []
    for item in profile["supplements"]:
        if day not in item["days"]:
            continue
        supplement = next((s for s in catalog if s["id"] == item["supplementId"]), None)
        if supplement:
            active.extend({"supplement": supplement, "dose": dose} for dose in item["doses"])
    return active


def supplement_totals(active: list[dict]) -> dict:
    """Energy and protein the day's supplements provide, which meals then do not need to."""
    totals = {"kcal": 0, "protein": 0}
    for entry in active:
        nutrition = entry["supplement"]["nutrition"] or {}
        totals["kcal"] += nutrition.get("kcal", 0) * entry["dose"]["servings"]
        totals["protein"] += nutrition.get("protein", 0) * entry["dose"]["servings"]
    return totals


def supplement_concerns(profile: dict, supplement: dict) -> list[dict]:
    """What makes a supplement a concern for this person, whatever the day: health flags, allergies and diet."""
    concerns = []
    flags = [f for f in supplement["cautions"] if f in profile["healthFlags"]]
    if flags:
        concerns.append({"code": "needs_professional_review", "flags": flags})
    allergens = [a for a in supplement["allergens"] if a in profile["allergens"]]
    if allergens:
        concerns.append({"code": "allergen", "allergens": allergens})
    if not fits_diet(supplement, profile):
        concerns.append({"code": "diet"})
    return concerns


def _issues_for(profile: dict, supplement: dict, time: float | None, wake: float, bed: float, window: dict | None) -> list[dict]:
    issues = supplement_concerns(profile, supplement)
    if time is None:
        issues.append({"code": "moment_not_planned"})
    if (
        time is not None and window and supplement["breaksFast"]
        and (time < window["start"] or time > window["end"] + WINDOW_GRACE_MINUTES)
    ):
        issues.append({"code": "breaks_fast"})
    if time is not None and supplement["caffeineMg"] > 0 and time - wake < AFTER_WAKE_MINUTES:
        issues.append({"code": "caffeine_on_waking"})
    if time is not None and supplement["caffeineMg"] > 0:
        hours_before_bed = (bed - time) / 60
        if hours_before_bed < CAFFEINE_CUTOFF_HOURS:
            issues.append({"code": "caffeine_close_to_bed", "hoursBeforeBed": js_round(hours_before_bed * 10) / 10})
    return issues


def _dose_time(dose: dict, anchors: dict, wake: float) -> float | None:
    if dose["anchor"] == "wake":
        return wake
    if dose["anchor"] == "after_wake":
        return wake + AFTER_WAKE_MINUTES
    if dose["anchor"] == "clock":
        return minutes_on_plan_day(dose["time"], wake) if dose.get("time") else None
    return anchors.get(dose["anchor"])


def schedule_supplements(profile: dict, active: list[dict], anchors: dict, wake: float, bed: float, window: dict | None) -> dict:
    """
    Places each dose at its moment (waking up, an hour after, a set time, the meal it goes with, or the end of the day's
    training) and flags what conflicts with the person's health, allergies, diet, sleep or eating window.
    It never removes or adds an item. `window` is today's eating window, when the person fasts today.
    """
    scheduled = []
    for entry in active:
        dose, supplement = entry["dose"], entry["supplement"]
        time = _dose_time(dose, anchors, wake)
        scheduled.append({
            "supplementId": supplement["id"],
            "servings": dose["servings"],
            "anchor": dose["anchor"],
            "time": time,
            "issues": _issues_for(profile, supplement, time, wake, bed, window),
        })
    caffeine = sum(e["supplement"]["caffeineMg"] * e["dose"]["servings"] for e in active)
    limit = CAFFEINE_PREGNANCY_LIMIT_MG if "pregnancy" in profile["healthFlags"] else CAFFEINE_LIMIT_MG
    notices = [{"code": "caffeine_over_limit", "caffeineMg": caffeine, "limitMg": limit}] if caffeine > limit else []
    return {
        "scheduled": sorted(scheduled, key=lambda s: math.inf if s["time"] is None else s["time"]),
        "notices": notices,
    }
