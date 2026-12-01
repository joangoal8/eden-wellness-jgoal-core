"""
Planning service: weekly plans stored per user and kept in sync with the profile.

Weeks are created on first read, from the current week up to MAX_WEEKS_AHEAD.
Past weeks are kept as they were generated.
"""
from datetime import date, datetime, timedelta
from zoneinfo import ZoneInfo

from fastapi import HTTPException, status
from sqlalchemy import delete, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from core.models.plan import PlanWeek
from core.models.user import UserProfile
from core.models.wellness import WellnessProfile
from core.planning import engine

MAX_WEEKS_AHEAD = 8
ROTATION_EPOCH = date(2026, 11, 23)  # A Monday: week 0 of the recipe rotation


def monday_of(day: date) -> date:
    return day - timedelta(days=day.weekday())


def today_for(profile: UserProfile) -> date:
    """Today in the user's timezone (UTC until they set one)."""
    return datetime.now(ZoneInfo(profile.timezone or "UTC")).date()


def rotation_for(week_start: date) -> int:
    return (week_start - ROTATION_EPOCH).days // 7


def parse_week(value: str, profile: UserProfile) -> date:
    """A Monday in ISO format, or "current"."""
    if value == "current":
        return monday_of(today_for(profile))
    try:
        week_start = date.fromisoformat(value)
    except ValueError:
        raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail="Week must be a date (YYYY-MM-DD) or 'current'")
    if week_start.weekday() != 0:
        raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail="Weeks start on Monday")
    return week_start


async def get_answers(session: AsyncSession, uid: str) -> dict:
    """Wellness answers, or 409 if onboarding has not been completed."""
    wellness = await session.get(WellnessProfile, uid)
    if not wellness:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Complete onboarding via PUT /api/wellness-profile before planning.",
        )
    return wellness.answers


def generate(week: PlanWeek, answers: dict) -> None:
    """(Re)generate the snapshot, keeping the user's manual changes."""
    week.days = engine.generate_week(
        answers,
        week.week_start,
        rotation=rotation_for(week.week_start),
        light_days=week.light_days,
        meal_choices=week.meal_choices,
        meal_portions=week.meal_portions,
        schedule_overrides=week.schedule_overrides,
    )
    week.engine_version = engine.ENGINE_VERSION
    week.generated_at = week.updated_at = datetime.utcnow()


async def get_week(session: AsyncSession, profile: UserProfile, week_start: date) -> PlanWeek:
    """
    The stored week, created on first read.

    Raises:
        404: For a past week that was never planned
        409: If onboarding has not been completed
        422: For a week further ahead than MAX_WEEKS_AHEAD
    """
    query = select(PlanWeek).where(PlanWeek.user_id == profile.uid, PlanWeek.week_start == week_start)
    week = (await session.execute(query)).scalar_one_or_none()
    if week:
        return week

    current = monday_of(today_for(profile))
    if week_start < current:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="There is no plan for this week")
    if week_start > current + timedelta(weeks=MAX_WEEKS_AHEAD):
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail=f"Plans can be created up to {MAX_WEEKS_AHEAD} weeks ahead",
        )

    answers = await get_answers(session, profile.uid)
    week = PlanWeek(user_id=profile.uid, week_start=week_start, engine_version=engine.ENGINE_VERSION)
    generate(week, answers)
    session.add(week)
    try:
        await session.commit()
    except IntegrityError:
        # Created concurrently by another request
        await session.rollback()
        return (await session.execute(query)).scalar_one()
    await session.refresh(week)
    return week


async def save(session: AsyncSession, week: PlanWeek, answers: dict) -> PlanWeek:
    generate(week, answers)
    session.add(week)
    await session.commit()
    await session.refresh(week)
    return week


async def regenerate_upcoming_weeks(session: AsyncSession, profile: UserProfile, answers: dict) -> None:
    """After a profile change: regenerate the current and future weeks. Past weeks stay as they were."""
    current = monday_of(today_for(profile))
    weeks = await session.execute(
        select(PlanWeek).where(PlanWeek.user_id == profile.uid, PlanWeek.week_start >= current)
    )
    for week in weeks.scalars().all():
        generate(week, answers)
    await session.commit()


async def delete_plans(session: AsyncSession, uid: str) -> None:
    """Delete every plan of a user. The caller commits."""
    await session.execute(delete(PlanWeek).where(PlanWeek.user_id == uid))
