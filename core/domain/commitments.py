"""Commitments the person repeats outside Eden, like a calendar's repeating events (as @eden/domain commitments.ts)."""
from typing import Literal

from core.domain.time import add_days, day_of_week, days_between, monday_of

CommitmentScope = Literal["this", "following", "all"]


def occurs_on(commitment: dict, date: str) -> bool:
    """Whether a repeating commitment happens on `date`."""
    recurrence = commitment["recurrence"]
    until = recurrence.get("until")
    if date < recurrence["startDate"] or (until and date > until) or date in commitment["exceptions"]:
        return False
    interval = max(1, recurrence["interval"])
    frequency = recurrence["frequency"]
    if frequency == "daily":
        return days_between(recurrence["startDate"], date) % interval == 0
    if frequency == "weekly":
        weeks = days_between(monday_of(recurrence["startDate"]), monday_of(date)) // 7
        return weeks % interval == 0 and day_of_week(date) in recurrence["days"]
    start_year, start_month, start_day = (int(part) for part in recurrence["startDate"].split("-"))
    year, month, day = (int(part) for part in date.split("-"))
    # A month without that day (the 31st in June) is skipped, as most calendars do
    return day == start_day and ((year - start_year) * 12 + (month - start_month)) % interval == 0


def occurrences_on(commitments: list[dict], date: str) -> list[dict]:
    """The occurrences on `date`, as the one-day commitments the planner schedules."""
    return [
        {
            "id": f"{item['id']}@{date}",
            "day": day_of_week(date),
            "title": item["title"],
            "start": item["start"],
            "end": item["end"],
            "recurringId": item["id"],
        }
        for item in commitments
        if occurs_on(item, date)
    ]


def without_occurrence(commitment: dict, date: str) -> dict:
    """"Only this day": the occurrence is dropped from the series (and can be replaced by a one-off commitment)."""
    return {**commitment, "exceptions": list(dict.fromkeys([*commitment["exceptions"], date]))}


def ended_before(commitment: dict, date: str) -> dict | None:
    """"This and following": the series ends the day before, so a changed series can start on `date`."""
    until = add_days(date, -1)
    if until < commitment["recurrence"]["startDate"]:
        return None
    return {**commitment, "recurrence": {**commitment["recurrence"], "until": until}}


def change_occurrence(
    commitments: list[dict], commitment_id: str, date: str, scope: CommitmentScope, draft: dict | None, new_id: str,
) -> dict:
    """
    Changes (or, with no draft, deletes) the occurrence of a repeating commitment on `date`, for that day only,
    from that day on, or for the whole series. A draft's `recurrence` of None means it no longer repeats.
    Returns the new `commitments` and the `oneOff` commitment to add on `date`, if the change leaves one there.
    """
    series = next((item for item in commitments if item["id"] == commitment_id), None)
    if series is None:
        return {"commitments": list(commitments), "oneOff": None}
    others = [item for item in commitments if item["id"] != commitment_id]
    one_off = {"id": new_id, "title": draft["title"], "start": draft["start"], "end": draft["end"]} if draft else None

    def starting_on(start_date: str, recurrence: dict) -> dict:
        return {
            "id": new_id,
            "title": draft["title"],
            "start": draft["start"],
            "end": draft["end"],
            "recurrence": {**recurrence, "startDate": start_date},
            "exceptions": [],
        }

    if scope == "this":
        return {"commitments": [*others, without_occurrence(series, date)], "oneOff": one_off}
    if scope == "following":
        ended = ended_before(series, date)
        kept = [*others, ended] if ended else others
        if not draft:
            return {"commitments": kept, "oneOff": None}
        if draft["recurrence"]:
            return {"commitments": [*kept, starting_on(date, draft["recurrence"])], "oneOff": None}
        return {"commitments": kept, "oneOff": one_off}
    if not draft:
        return {"commitments": others, "oneOff": None}
    if not draft["recurrence"]:
        return {"commitments": others, "oneOff": one_off}
    changed = {
        **series,
        "title": draft["title"],
        "start": draft["start"],
        "end": draft["end"],
        "recurrence": {**draft["recurrence"], "startDate": series["recurrence"]["startDate"]},
    }
    return {"commitments": [*others, changed], "oneOff": None}
