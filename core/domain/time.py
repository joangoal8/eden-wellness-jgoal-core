"""Clock times, plan-day minutes and ISO dates (as @eden/domain time.ts)."""
import math
import re
from datetime import date, timedelta

MINUTES_PER_DAY = 1440

CLOCK_PATTERN = re.compile(r"([01]\d|2[0-3]):([0-5]\d)")
ISO_DATE_PATTERN = re.compile(r"\d{4}-\d{2}-\d{2}")
EPOCH = date(1970, 1, 1)


def js_round(value: float) -> int:
    """Math.round: halves round up (Python's round() rounds them to even)."""
    return math.floor(value + 0.5)


def js_div(numerator: float, denominator: float) -> float:
    """Division with JavaScript semantics: x/0 is ±Infinity and 0/0 is NaN, instead of an error."""
    if denominator == 0:
        return math.nan if numerator == 0 else math.copysign(math.inf, numerator)
    return numerator / denominator


def number_label(value: float) -> str:
    """A number as JavaScript prints it in a template string: 540.0 is "540", 540.5 is "540.5"."""
    return str(int(value)) if float(value).is_integer() else repr(float(value))


def is_clock_time(value: str) -> bool:
    return isinstance(value, str) and CLOCK_PATTERN.fullmatch(value) is not None


def clock_to_minutes(clock: str) -> int:
    match = CLOCK_PATTERN.fullmatch(clock)
    if not match:
        raise ValueError(f"Invalid clock time: {clock}")
    return int(match.group(1)) * 60 + int(match.group(2))


def minutes_to_clock(minutes: float) -> str:
    wrapped = js_round(minutes) % MINUTES_PER_DAY
    return f"{wrapped // 60:02d}:{wrapped % 60:02d}"


def minutes_on_plan_day(clock: str, wake: float) -> int:
    """Places a clock time on a plan day that starts at `wake`, so night hours follow the evening."""
    minutes = clock_to_minutes(clock)
    return minutes + MINUTES_PER_DAY if minutes < wake else minutes


def parse_iso_date(value: str) -> date:
    if not isinstance(value, str) or not ISO_DATE_PATTERN.fullmatch(value):
        raise ValueError(f"Invalid ISO date: {value}")
    try:
        return date.fromisoformat(value)
    except ValueError:
        raise ValueError(f"Invalid ISO date: {value}") from None


def add_days(value: str, days: int) -> str:
    return (parse_iso_date(value) + timedelta(days=days)).isoformat()


def days_between(start: str, end: str) -> int:
    """Whole days from `start` to `end`; negative when `end` is earlier."""
    return (parse_iso_date(end) - parse_iso_date(start)).days


def day_of_week(value: str) -> int:
    """Monday is 0."""
    return parse_iso_date(value).weekday()


def monday_of(value: str) -> str:
    day = parse_iso_date(value)
    return (day - timedelta(days=day.weekday())).isoformat()


def week_number(week_start: str) -> int:
    """Stable week number used to rotate recipes without depending on the current time."""
    return (parse_iso_date(monday_of(week_start)) - EPOCH).days // 7
