"""
Plans router - Weekly plan, day changes, meals, explanation and calendar export.

Weeks are addressed by their Monday (YYYY-MM-DD) or "current", in the user's timezone.
"""
from datetime import date, timedelta

from fastapi import APIRouter, HTTPException, Response, status

from core.content import library
from core.models.plan import PlanWeek
from core.planning import engine
from core.planning.calendar import week_to_ics
from core.schemas.content import MealSlot
from core.schemas.plan import (
    DayUpdateRequest,
    ExplanationItem,
    MealChoiceRequest,
    PlanDay,
    PlanMetrics,
    TaskScheduleRequest,
    WeekPlanResponse,
    to_plan_day,
)
from core.services import planning
from core.utils.dependencies import DBSession, RegisteredProfile

router = APIRouter(prefix="/api/plans", tags=["plans"])


def to_response(week: PlanWeek) -> WeekPlanResponse:
    return WeekPlanResponse(
        week_start=week.week_start,
        week_end=week.week_start + timedelta(days=6),
        generated_at=week.generated_at,
        engine_version=week.engine_version,
        days=[to_plan_day(d) for d in week.days],
        metrics=PlanMetrics(**engine.weekly_metrics(week.days)),
    )


async def _week_of_day(session, profile, day: date) -> tuple[PlanWeek, int]:
    week = await planning.get_week(session, profile, planning.monday_of(day))
    return week, day.weekday()


@router.get("/weeks/{week}", response_model=WeekPlanResponse)
async def get_week(week: str, session: DBSession, profile: RegisteredProfile) -> WeekPlanResponse:
    """
    The plan for a week, created on first read.

    Raises:
        404: Past week that was never planned
        409: Onboarding not completed
        422: Not a Monday, or more than 8 weeks ahead
    """
    return to_response(await planning.get_week(session, profile, planning.parse_week(week, profile)))


@router.post("/weeks/{week}/regenerate", response_model=WeekPlanResponse)
async def regenerate_week(
    week: str,
    session: DBSession,
    profile: RegisteredProfile,
    reset_changes: bool = False,
) -> WeekPlanResponse:
    """Rebuild a week from the current profile. With reset_changes, manual changes are discarded."""
    plan = await planning.get_week(session, profile, planning.parse_week(week, profile))
    if reset_changes:
        plan.light_days, plan.meal_choices, plan.meal_portions, plan.schedule_overrides = [], {}, {}, {}
    answers = await planning.get_answers(session, profile.uid)
    return to_response(await planning.save(session, plan, answers))


@router.get("/weeks/{week}/explanation", response_model=list[ExplanationItem])
async def explain_week(week: str, session: DBSession, profile: RegisteredProfile) -> list[ExplanationItem]:
    """Why the plan looks like this."""
    plan = await planning.get_week(session, profile, planning.parse_week(week, profile))
    answers = await planning.get_answers(session, profile.uid)
    return [ExplanationItem(**item) for item in engine.plan_explanation(answers, plan.days)]


@router.get("/weeks/{week}/calendar.ics", response_class=Response)
async def export_calendar(week: str, session: DBSession, profile: RegisteredProfile) -> Response:
    """The week as an iCalendar file, in the device's local time."""
    plan = await planning.get_week(session, profile, planning.parse_week(week, profile))
    return Response(
        content=week_to_ics(plan.days, plan.generated_at),
        media_type="text/calendar; charset=utf-8",
        headers={"Content-Disposition": f'attachment; filename="eden-{plan.week_start.isoformat()}.ics"'},
    )


@router.get("/days/{day}", response_model=PlanDay)
async def get_day(day: date, session: DBSession, profile: RegisteredProfile) -> PlanDay:
    """One day of the plan."""
    week, index = await _week_of_day(session, profile, day)
    return to_plan_day(week.days[index])


@router.patch("/days/{day}", response_model=PlanDay)
async def update_day(day: date, request: DayUpdateRequest, session: DBSession, profile: RegisteredProfile) -> PlanDay:
    """Make a day light (training and food only) or restore it."""
    week, index = await _week_of_day(session, profile, day)
    light = set(week.light_days)
    light = light | {index} if request.light else light - {index}
    week.light_days = sorted(light)
    week = await planning.save(session, week, await planning.get_answers(session, profile.uid))
    return to_plan_day(week.days[index])


@router.patch("/days/{day}/tasks/{task_id}", response_model=PlanDay)
async def schedule_task(
    day: date,
    task_id: str,
    request: TaskScheduleRequest,
    session: DBSession,
    profile: RegisteredProfile,
) -> PlanDay:
    """
    Fix the start time of a routine (or null for the proposed time).

    If the time overlaps something else, the routine is returned as pending with the reason.

    Raises:
        404: The routine is not requested on that day
    """
    week, index = await _week_of_day(session, profile, day)
    answers = await planning.get_answers(session, profile.uid)
    if task_id not in {t["id"] for t in engine.requests_for_day(answers, index)}:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="This routine is not planned on that day")
    overrides = dict(week.schedule_overrides)
    key = f"{index}:{task_id}"
    if request.start:
        overrides[key] = request.start
    else:
        overrides.pop(key, None)
    week.schedule_overrides = overrides
    week = await planning.save(session, week, answers)
    return to_plan_day(week.days[index])


@router.put("/days/{day}/meals/{slot}", response_model=PlanDay)
async def choose_meal(
    day: date,
    slot: MealSlot,
    request: MealChoiceRequest,
    session: DBSession,
    profile: RegisteredProfile,
) -> PlanDay:
    """
    Choose the recipe and portion for a meal.

    Raises:
        404: Unknown recipe
        409: The recipe does not fit the meal or the user's food preferences
    """
    week, index = await _week_of_day(session, profile, day)
    answers = await planning.get_answers(session, profile.uid)
    key = f"{index}:{slot}"
    choices, portions = dict(week.meal_choices), dict(week.meal_portions)
    if request.recipe_id:
        recipe = library.recipes().get(request.recipe_id)
        if not recipe:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Recipe not found")
        if not library.recipe_matches_slot(recipe, slot):
            raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail={"error": "wrong_meal", "slot": slot})
        if recipe["requiresAirfryer"] and not answers["airfryer"]:
            raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail={"error": "needs_airfryer"})
        reasons = library.recipe_exclusions(recipe, answers)
        if reasons:
            raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail={"error": "not_compatible", "reasons": reasons})
        choices[key] = request.recipe_id
    else:
        choices.pop(key, None)
    portions[key] = request.portion
    week.meal_choices, week.meal_portions = choices, portions
    week = await planning.save(session, week, answers)
    return to_plan_day(week.days[index])
