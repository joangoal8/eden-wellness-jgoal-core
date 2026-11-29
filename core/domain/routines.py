"""Personal routines requested each day, by priority (as @eden/domain routines.ts)."""
from core.domain.nutrition import needs_professional_review
from core.domain.time import js_round

PROGRAM_SESSION_MINUTES = 40
CARDIO_WARMUP_COOLDOWN = 10
MIN_CARDIO_ACTIVE = 5
MIN_COMPLEMENT_MINUTES = 5
WEEKLY_REVIEW_MINUTES = 15
SUNDAY = 6


def _scaled(minutes: float, scale: float) -> int:
    return max(MIN_COMPLEMENT_MINUTES, js_round(minutes * scale))


def _strength_request(profile: dict, day: int, review_needed: bool) -> dict:
    strength = profile["routines"]["strength"]
    minutes = strength["minutes"]
    if review_needed:
        blocked = {"code": "needs_professional_review"}
    elif minutes < PROGRAM_SESSION_MINUTES:
        blocked = {"code": "session_shorter_than_program", "programMinutes": PROGRAM_SESSION_MINUTES, "reservedMinutes": minutes}
    else:
        blocked = None
    return {
        "block": {
            "id": "strength",
            "kind": "strength",
            "minutes": minutes + profile["transitionMinutes"],
            "activeMinutes": minutes,
            "workoutKey": "A" if strength["days"].index(day) % 2 == 0 else "B",
            "evidenceId": "activity",
        },
        "blockedBy": blocked,
    }


def _cardio_request(profile: dict, review_needed: bool) -> dict:
    cardio = profile["routines"]["cardio"]
    if review_needed:
        blocked = {"code": "needs_professional_review"}
    elif cardio["intensity"] == "vigorous" and profile["experience"] == "new":
        blocked = {"code": "intensity_needs_review"}
    else:
        blocked = None
    return {
        "block": {
            "id": "cardio",
            "kind": "cardio",
            "minutes": cardio["minutes"] + profile["transitionMinutes"],
            "activeMinutes": max(MIN_CARDIO_ACTIVE, cardio["minutes"] - CARDIO_WARMUP_COOLDOWN),
            "intensity": cardio["intensity"],
            "evidenceId": "activity",
        },
        "blockedBy": blocked,
    }


def _practice_blocked_by(profile: dict, review_needed: bool) -> dict | None:
    if review_needed:
        return {"code": "needs_professional_review"}
    return None if profile["routines"]["practiceKnown"] else {"code": "practice_not_confirmed"}


def routine_requests(profile: dict, day: int, is_light: bool) -> list[dict]:
    """Ordered by priority: earlier requests get first claim on the day's free time."""
    routines, scale = profile["routines"], profile["complementScale"]
    review_needed = needs_professional_review(profile)
    requests = []
    if day in routines["strength"]["days"]:
        requests.append(_strength_request(profile, day, review_needed))
    if day in routines["cardio"]["days"]:
        requests.append(_cardio_request(profile, review_needed))
    if day in routines["prep"]["days"]:
        requests.append({"block": {"id": "prep", "kind": "prep", "minutes": routines["prep"]["minutes"], "evidenceId": "diet"}, "blockedBy": None})
    if is_light:
        return requests

    if day in routines["learning"]["days"]:
        requests.append({"block": {"id": "learning", "kind": "learning", "minutes": _scaled(routines["learning"]["minutes"], scale)}, "blockedBy": None})
    if day in routines["connection"]["days"]:
        requests.append({"block": {"id": "connection", "kind": "connection", "minutes": _scaled(routines["connection"]["minutes"], scale)}, "blockedBy": None})
    if day == SUNDAY:
        requests.append({"block": {"id": "review", "kind": "review", "minutes": WEEKLY_REVIEW_MINUTES}, "blockedBy": None})
    if routines["sauna"]["enabled"] and day in routines["sauna"]["days"]:
        requests.append({
            "block": {"id": "sauna", "kind": "optional", "minutes": routines["sauna"]["minutes"], "evidenceId": "sauna"},
            "blockedBy": _practice_blocked_by(profile, review_needed),
        })
    if routines["cold"]["enabled"] and day in routines["cold"]["days"]:
        blocked = _practice_blocked_by(profile, review_needed)
        hypertrophy_day = profile["body"]["goal"] == "muscle" and day in routines["strength"]["days"]
        requests.append({
            "block": {"id": "cold", "kind": "optional", "minutes": routines["cold"]["minutes"], "evidenceId": "cold"},
            "blockedBy": blocked or ({"code": "conflicts_with_hypertrophy"} if hypertrophy_day else None),
        })
    return requests
