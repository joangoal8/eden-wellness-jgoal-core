"""Free time between taken intervals (as @eden/domain intervals.ts)."""


def is_free(taken: list[dict], start: float, end: float) -> bool:
    return end > start and not any(start < item["end"] and end > item["start"] for item in taken)


def free_intervals(taken: list[dict], start: float, end: float) -> list[dict]:
    overlapping = sorted((i for i in taken if i["end"] > start and i["start"] < end), key=lambda i: i["start"])
    gaps = []
    cursor = start
    for item in overlapping:
        if item["start"] > cursor:
            gaps.append({"start": cursor, "end": min(item["start"], end)})
        cursor = max(cursor, item["end"])
    if cursor < end:
        gaps.append({"start": cursor, "end": end})
    return gaps


def find_slot(taken: list[dict], start: float, end: float, minutes: float, preferred: float | None = None) -> float | None:
    """The first gap at or after `preferred`, then any earlier gap that fits."""
    preferred = start if preferred is None else preferred
    gaps = free_intervals(taken, start, end)
    for gap in gaps:
        candidate = max(gap["start"], preferred)
        if candidate + minutes <= gap["end"]:
            return candidate
    for gap in gaps:
        if gap["end"] - gap["start"] >= minutes:
            return gap["start"]
    return None


def largest_gap(taken: list[dict], start: float, end: float) -> float:
    return max([0, *(gap["end"] - gap["start"] for gap in free_intervals(taken, start, end))])
