"""Weekly plan request/response schemas."""
from datetime import date, datetime
from typing import Any, Literal

from pydantic import BaseModel, Field

from core.planning.engine import PORTIONS, clock_label
from core.schemas.wellness import ClockTime


class PlanItem(BaseModel):
    """
    An activity, timeline block or pending block.

    `start`/`end` are minutes from 00:00 of the day's date (>= 1440 is the next day).
    Pending (unplaced) blocks have no times and carry a `reason`.
    """
    id: str
    title: str
    minutes: float
    type: str | None = None  # Timeline only: meal, cook, strength, work, free, sleep, pause...
    kind: str | None = None
    start: float | None = None
    end: float | None = None
    start_time: str | None = None  # "HH:MM"
    end_time: str | None = None
    ends_next_day: bool = False
    pillar: str | None = None
    category: str | None = None
    icon: str | None = None
    color: str | None = None
    description: str | None = None
    why: str | None = None
    evidence: str | None = None  # Reference id, see /api/evidence
    priority: int | None = None
    scope: str | None = None  # personal, work, meal
    active_minutes: int | None = None
    buffer: int | None = None
    intensity: str | None = None
    session_minutes: int | None = None
    workout: dict[str, Any] | None = None  # Strength session: key A/B, see /api/workouts/{key}
    source: dict[str, Any] | None = None  # Source document id and page
    meal_slot: str | None = None
    recipe_id: str | None = None
    portion: float | None = None
    blocked: str | None = None
    reason: str | None = None  # Why a block is pending


class MealAssignment(BaseModel):
    """Recipe assigned to a meal."""
    slot: str
    recipe_id: str | None  # None: no compatible recipe, the user must choose one
    portion: float
    in_work: bool
    tupper: bool  # Packed meal: cooked before work
    cook_minutes: int
    source: dict[str, Any] | None
    preparation_pending: bool


class PlanDay(BaseModel):
    """One day of the plan."""
    day: int  # 0 Monday ... 6 Sunday
    date: date
    capacity: float  # Minutes available for personal routines
    budget: float  # Minutes used by personal routines
    work_minutes: float
    work_presence: float
    sleep_hours: float
    light: bool  # Light day: complementary routines removed
    wake: int
    bed: int
    requested_minutes: float
    actions: list[PlanItem]
    unplaced: list[PlanItem]
    timeline: list[PlanItem]
    meals: list[MealAssignment]
    notices: list[str]


class PlanMetrics(BaseModel):
    """Planned weekly totals."""
    strength_sessions: int
    strength_minutes: int
    cardio_minutes: int
    aerobic_equivalent_minutes: int  # Moderate minutes count once, vigorous twice
    personal_minutes: float
    work_focus_minutes: float
    unplaced: int


class WeekPlanResponse(BaseModel):
    """Plan for one week."""
    week_start: date
    week_end: date
    generated_at: datetime
    engine_version: int
    days: list[PlanDay]
    metrics: PlanMetrics


class ExplanationItem(BaseModel):
    icon: str
    title: str
    text: str


class DayUpdateRequest(BaseModel):
    """Light day: keep training and food, drop complementary routines."""
    light: bool


class TaskScheduleRequest(BaseModel):
    """Fix the start time of a routine, or null to return to the proposed time."""
    start: ClockTime | None


class MealChoiceRequest(BaseModel):
    """Choose a recipe and portion for a meal. recipe_id null returns to the automatic pick."""
    recipe_id: str | None = None
    portion: Literal[PORTIONS] = Field(default=1)


def _with_times(item: dict) -> dict:
    if item.get("start") is None:
        return item
    return {
        **item,
        "start_time": clock_label(item["start"]),
        "end_time": clock_label(item["end"]),
        "ends_next_day": item["end"] > 1440,
    }


def to_plan_day(day: dict) -> PlanDay:
    return PlanDay(**{
        **day,
        "actions": [_with_times(i) for i in day["actions"]],
        "unplaced": day["unplaced"],
        "timeline": [_with_times(i) for i in day["timeline"]],
    })

