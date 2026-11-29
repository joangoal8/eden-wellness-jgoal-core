"""Eating windows the person already follows (as @eden/domain fasting.ts)."""
from core.domain.nutrition import needs_professional_review
from core.domain.time import minutes_on_plan_day


def eating_window(profile: dict, day: int, wake: float) -> dict:
    """
    The eating window for one plan day. Fasting is a choice the person already makes, so Eden only applies
    it when nothing in the profile calls for professional review (health flags, minors). With a history of
    disordered eating the window is dropped without comment, so the plan never brings fasting up.
    """
    fasting = profile["fasting"]
    if not fasting["enabled"] or day not in fasting["days"] or "eating" in profile["healthFlags"]:
        return {"kind": "none"}
    if needs_professional_review(profile):
        return {"kind": "needs_review"}
    start = minutes_on_plan_day(fasting["firstMeal"], wake)
    end = minutes_on_plan_day(fasting["lastMeal"], start)
    return {"kind": "active", "window": {"start": start, "end": end}} if end > start else {"kind": "none"}


def meal_time_in_window(slot: str, target: float, window: dict) -> float | None:
    """Breakfast and snacks outside the window are left out; main meals move to its nearest edge."""
    if window["start"] <= target <= window["end"]:
        return target
    if slot in ("breakfast", "snack"):
        return None
    return window["start"] if target < window["start"] else window["end"]
