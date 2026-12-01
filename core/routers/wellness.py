"""
Wellness router - Onboarding questionnaire.

The questionnaire contains health data, so saving it requires the
health_data_processing consent (see /api/account/consents).
"""
from datetime import datetime, timedelta

from fastapi import APIRouter, HTTPException, Response, status
from pydantic import ValidationError

from core.content import onboarding as catalog
from core.models.wellness import WellnessProfile
from core.planning import engine
from core.schemas.plan import PlanMetrics, WeekPlanResponse, to_plan_day
from core.schemas.wellness import (
    OnboardingOptionsResponse,
    OptionItem,
    WellnessAnswers,
    WellnessAnswersPatch,
    WellnessProfileResponse,
)
from core.services import planning
from core.services.consent import require_health_consent
from core.utils.dependencies import DBSession, RegisteredProfile

router = APIRouter(prefix="/api", tags=["wellness"])

SCHEMA_VERSION = 1


def _labels(options: dict[str, str]) -> list[OptionItem]:
    return [OptionItem(key=key, label=label) for key, label in options.items()]


def _titled(options: dict[str, dict[str, str]]) -> list[OptionItem]:
    return [
        OptionItem(
            key=key,
            label=item["title"],
            description=item.get("description"),
            icon=item.get("icon"),
            pillar=item.get("pillar"),
        )
        for key, item in options.items()
    ]


def _to_response(profile: WellnessProfile) -> WellnessProfileResponse:
    answers = WellnessAnswers.model_validate(profile.answers)
    return WellnessProfileResponse(
        answers=answers,
        schema_version=profile.schema_version,
        needs_professional_review=answers.needs_professional_review,
        created_at=profile.created_at,
        updated_at=profile.updated_at,
    )


@router.get("/onboarding/options", response_model=OnboardingOptionsResponse)
async def get_onboarding_options() -> OnboardingOptionsResponse:
    """
    Options, labels, limits and defaults to render the questionnaire.

    Public: it contains no user data.
    """
    return OnboardingOptionsResponse(
        days=catalog.DAY_NAMES,
        pillars=_titled(catalog.PILLARS),
        goals=_titled(catalog.GOALS),
        barriers=_labels(catalog.BARRIERS),
        values=_labels(catalog.VALUES),
        inspirations=_titled(catalog.INSPIRATIONS),
        health_flags=_labels(catalog.HEALTH_FLAGS),
        allergens=_labels(catalog.ALLERGENS),
        body_goals=_labels(catalog.BODY_GOALS),
        rhythms=_labels(catalog.RHYTHMS),
        coefficients=_labels(catalog.COEFFICIENTS),
        experience=_labels(catalog.EXPERIENCE),
        phases=_labels(catalog.PHASES),
        cardio_modes=_labels(catalog.CARDIO_MODES),
        cardio_intensities=_labels(catalog.CARDIO_INTENSITIES),
        diets=_labels(catalog.DIETS),
        activity_factors=_labels(catalog.ACTIVITY_FACTORS),
        learning_styles=_labels(catalog.LEARNING_STYLES),
        tones=_labels(catalog.TONES),
        rest_levels=_labels(catalog.REST_LEVELS),
        equipment=_labels(catalog.EQUIPMENT),
        lunch_prep=_labels(catalog.LUNCH_PREP),
        limits={
            "goals": catalog.MAX_GOALS,
            "barriers": catalog.MAX_BARRIERS,
            "values": catalog.MAX_VALUES,
            "other_allergies": catalog.MAX_OTHER_ALLERGIES,
            "disliked_ingredients": catalog.MAX_DISLIKED_INGREDIENTS,
        },
        defaults={
            name: field.get_default(call_default_factory=True)
            for name, field in WellnessAnswers.model_fields.items()
            if not field.is_required()
        },
    )


@router.get("/wellness-profile", response_model=WellnessProfileResponse)
async def get_wellness_profile(
    session: DBSession,
    profile: RegisteredProfile,
) -> WellnessProfileResponse:
    """
    Get the current user's questionnaire.

    Raises:
        404: If onboarding has not been completed
    """
    wellness = await session.get(WellnessProfile, profile.uid)
    if not wellness:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Wellness profile not found. Complete onboarding via PUT /api/wellness-profile",
        )
    return _to_response(wellness)


@router.put("/wellness-profile", response_model=WellnessProfileResponse)
async def put_wellness_profile(
    request: WellnessAnswers,
    session: DBSession,
    profile: RegisteredProfile,
    response: Response,
) -> WellnessProfileResponse:
    """
    Create or replace the questionnaire (end of onboarding).

    Raises:
        403: If the health_data_processing consent has not been granted
    """
    await require_health_consent(session, profile.uid)

    wellness = await session.get(WellnessProfile, profile.uid)
    now = datetime.utcnow()
    if wellness:
        wellness.answers = request.model_dump(mode="json")
        wellness.schema_version = SCHEMA_VERSION
        wellness.updated_at = now
    else:
        wellness = WellnessProfile(
            uid=profile.uid,
            schema_version=SCHEMA_VERSION,
            answers=request.model_dump(mode="json"),
            created_at=now,
            updated_at=now,
        )
        session.add(wellness)
        response.status_code = status.HTTP_201_CREATED

    await session.commit()
    await session.refresh(wellness)
    await planning.regenerate_upcoming_weeks(session, profile, wellness.answers)
    return _to_response(wellness)


@router.patch("/wellness-profile", response_model=WellnessProfileResponse)
async def patch_wellness_profile(
    request: WellnessAnswersPatch,
    session: DBSession,
    profile: RegisteredProfile,
) -> WellnessProfileResponse:
    """
    Update some answers (settings screen). The merged result is validated as a whole.

    Raises:
        403: If the health_data_processing consent has not been granted
        404: If onboarding has not been completed
        422: If the merged answers are not valid
    """
    await require_health_consent(session, profile.uid)

    wellness = await session.get(WellnessProfile, profile.uid)
    if not wellness:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Wellness profile not found. Complete onboarding via PUT /api/wellness-profile",
        )

    merged = {**wellness.answers, **request.model_dump(exclude_unset=True)}
    try:
        answers = WellnessAnswers.model_validate(merged)
    except ValidationError as e:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail=e.errors(include_url=False, include_context=False),
        )

    wellness.answers = answers.model_dump(mode="json")
    wellness.updated_at = datetime.utcnow()
    await session.commit()
    await session.refresh(wellness)
    await planning.regenerate_upcoming_weeks(session, profile, wellness.answers)
    return _to_response(wellness)


@router.delete("/wellness-profile", status_code=status.HTTP_204_NO_CONTENT)
async def delete_wellness_profile(
    session: DBSession,
    profile: RegisteredProfile,
) -> None:
    """Delete the questionnaire and its plans to restart onboarding. Idempotent."""
    await planning.delete_plans(session, profile.uid)
    wellness = await session.get(WellnessProfile, profile.uid)
    if wellness:
        await session.delete(wellness)
    await session.commit()


@router.post("/wellness-profile/preview", response_model=WeekPlanResponse)
async def preview_plan(
    request: WellnessAnswers,
    session: DBSession,
    profile: RegisteredProfile,
) -> WeekPlanResponse:
    """
    The current week planned from these answers, without saving anything (onboarding summary).

    Raises:
        403: If the health_data_processing consent has not been granted
    """
    await require_health_consent(session, profile.uid)
    answers = request.model_dump(mode="json")
    week_start = planning.monday_of(planning.today_for(profile))
    days = engine.generate_week(answers, week_start, rotation=planning.rotation_for(week_start))
    return WeekPlanResponse(
        week_start=week_start,
        week_end=week_start + timedelta(days=6),
        generated_at=datetime.utcnow(),
        engine_version=engine.ENGINE_VERSION,
        days=[to_plan_day(d) for d in days],
        metrics=PlanMetrics(**engine.weekly_metrics(days)),
    )
