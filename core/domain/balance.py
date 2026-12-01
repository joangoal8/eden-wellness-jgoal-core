"""The balance wheel from weekly reviews (as @eden/domain balance.ts)."""
from core.domain.time import add_days

LIFE_AREAS = ("body", "mind", "spirit", "work", "relationships")
WEEKS = 26
# How far below the person's own average of the other areas an area has to be to stand out
GAP = 2


def balance_summary(reviews: list[dict], today: str) -> dict | None:
    """
    The latest review that rated anything, each area's average over the last 26 weeks, and the area
    rated lowest in the latest review when it is clearly lower than the rest.
    """
    since = add_days(today, -WEEKS * 7)
    rated = sorted(
        (review for review in reviews if review["weekStart"] >= since and review.get("balance")),
        key=lambda review: review["weekStart"],
    )
    if not rated:
        return None
    latest = rated[-1]

    average = {}
    for area in LIFE_AREAS:
        values = [review["balance"][area] for review in rated if review["balance"].get(area) is not None]
        if values:
            average[area] = sum(values) / len(values)

    ratings = latest["balance"]
    scored = [area for area in LIFE_AREAS if ratings.get(area) is not None]
    lowest = None
    for area in scored:
        if lowest is None or ratings[area] < ratings[lowest]:
            lowest = area
    others = [area for area in scored if area != lowest]
    others_average = sum(ratings[area] for area in others) / len(others) if others else None
    needs_care = lowest if lowest is not None and others_average is not None and others_average - ratings[lowest] >= GAP else None

    return {"latest": {"weekStart": latest["weekStart"], "ratings": ratings}, "average": average, "needsCare": needs_care}
