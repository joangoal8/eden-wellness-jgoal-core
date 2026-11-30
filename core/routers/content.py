"""
Content router - Recipes, exercises, strength sessions, supplements, source documents and references.

Content is licensed material: every endpoint requires authentication.
"""
from fastapi import APIRouter, HTTPException, Query, status

from core.content import library
from core.models.wellness import WellnessProfile
from core.schemas.content import (
    Compatibility,
    Equipment,
    EvidenceItem,
    ExerciseCategory,
    ExerciseDetail,
    ExerciseSummary,
    Image,
    MealSlot,
    RecipeDetail,
    RecipeListResponse,
    RecipeSummary,
    SourcePage,
    SourceSummary,
    SupplementItem,
    WorkoutExercise,
    WorkoutKey,
    WorkoutResponse,
)
from core.utils.dependencies import CurrentUser, DBSession

router = APIRouter(prefix="/api", tags=["content"])


def _not_found(kind: str) -> HTTPException:
    return HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=f"{kind} not found")


def _images(image_ids: list[str]) -> list[Image]:
    return [
        Image(id=i, url=library.media_url(i), thumbnail_url=library.media_url(i, thumbnail=True))
        for i in image_ids
    ]


def _thumbnail(image_ids: list[str]) -> str | None:
    return library.media_url(image_ids[0], thumbnail=True) if image_ids else None


def _recipe_summary(recipe: dict) -> RecipeSummary:
    return RecipeSummary(
        id=recipe["id"],
        title=recipe["title"],
        category=recipe["category"],
        source_id=recipe["sourceId"],
        page=recipe["page"],
        minutes=recipe["publishedMinutes"],
        active_minutes=recipe["activeMinutes"],
        diet=recipe["diet"],
        allergens=recipe["allergens"]["contains"],
        kcal=recipe["nutrition"]["kcal"],
        auto_eligible=recipe["autoEligible"],
        requires_airfryer=recipe["requiresAirfryer"],
        thumbnail_url=_thumbnail(recipe["imageIds"]),
    )


def _exercise_summary(exercise: dict) -> ExerciseSummary:
    return ExerciseSummary(
        id=exercise["id"],
        title=exercise["title"],
        category=exercise["category"],
        page=exercise["page"],
        thumbnail_url=_thumbnail(exercise["imageIds"]),
    )


def _supplement(item: dict) -> SupplementItem:
    return SupplementItem(
        **{k: item[k] for k in ("id", "title", "category", "serving", "nutrition", "diet", "allergens",
                                "cautions", "evidence", "sources")},
        caffeine_mg=item["caffeineMg"],
        breaks_fast=item["breaksFast"],
        caution_text=item["cautionText"],
        review_status=item["reviewStatus"],
    )


@router.get("/recipes", response_model=RecipeListResponse)
async def list_recipes(
    session: DBSession,
    user: CurrentUser,
    q: str | None = Query(default=None, max_length=100, description="Search by dish or ingredient"),
    source: str | None = Query(default=None, description="Recipe book id, e.g. breakfast or airfryer"),
    slot: MealSlot | None = Query(default=None, description="Meal the recipe is valid for"),
    compatible: bool = Query(default=False, description="Only recipes that fit the user's diet, allergies and dislikes"),
    limit: int = Query(default=50, ge=1, le=100),
    offset: int = Query(default=0, ge=0),
) -> RecipeListResponse:
    """
    Search the recipe books.

    Raises:
        409: If compatible=true and onboarding has not been completed
        422: If the recipe book does not exist
    """
    if source is not None and (source not in library.sources() or source == "exercise"):
        raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail=f"Unknown recipe book: {source}")

    answers = None
    if compatible:
        wellness = await session.get(WellnessProfile, user["uid"])
        if not wellness:
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail="Complete onboarding to filter recipes by your food preferences.",
            )
        answers = wellness.answers

    query = library.fold(q) if q else None
    matches = [
        recipe
        for recipe in library.recipes().values()
        if (source is None or recipe["sourceId"] == source)
        and (slot is None or library.recipe_matches_slot(recipe, slot))
        and (answers is None or library.recipe_compatible(recipe, answers))
        and (query is None or query in library.fold(" ".join([recipe["title"], *recipe["ingredients"]])))
    ]
    return RecipeListResponse(
        total=len(matches),
        items=[_recipe_summary(r) for r in matches[offset:offset + limit]],
    )


@router.get("/recipes/{recipe_id}", response_model=RecipeDetail)
async def get_recipe(recipe_id: str, session: DBSession, user: CurrentUser) -> RecipeDetail:
    """Full recipe, with its allergens and whether it fits the current user."""
    recipe = library.recipes().get(recipe_id)
    if not recipe:
        raise _not_found("Recipe")
    wellness = await session.get(WellnessProfile, user["uid"])
    compatibility = None
    if wellness:
        reasons = library.recipe_exclusions(recipe, wellness.answers)
        compatibility = Compatibility(compatible=not reasons, reasons=reasons)
    allergens = recipe["allergens"]
    return RecipeDetail(
        **_recipe_summary(recipe).model_dump(),
        source_title=library.sources()[recipe["sourceId"]]["title"],
        pages=recipe["pages"],
        ingredients=recipe["ingredients"],
        steps=recipe["steps"],
        nutrition=recipe["nutrition"],
        serving_basis=recipe["servingBasis"],
        warnings=recipe["warnings"],
        requires_advance_prep=recipe["requiresAdvancePrep"],
        allergen_info={
            "contains": allergens["contains"],
            "conditional": allergens["conditional"],
            "to_verify": allergens["toVerify"],
            "evidence": recipe["allergenEvidence"],
        },
        compatibility=compatibility,
        images=_images(recipe["imageIds"]),
    )


@router.get("/exercises", response_model=list[ExerciseSummary])
async def list_exercises(
    user: CurrentUser,
    category: ExerciseCategory | None = None,
) -> list[ExerciseSummary]:
    """Exercise sheets, optionally by category."""
    return [
        _exercise_summary(e)
        for e in library.exercises().values()
        if category is None or e["category"] == category
    ]


@router.get("/exercises/{exercise_id}", response_model=ExerciseDetail)
async def get_exercise(exercise_id: str, user: CurrentUser) -> ExerciseDetail:
    """Exercise sheet with objective, step-by-step methods, series and rest."""
    exercise = library.exercises().get(exercise_id)
    if not exercise:
        raise _not_found("Exercise")
    return ExerciseDetail(
        **_exercise_summary(exercise).model_dump(),
        **{k: exercise[k] for k in ("series", "rest", "objective", "methods", "level", "easier", "harder", "description")},
        images=_images(exercise["imageIds"]),
    )


@router.get("/workouts/{key}", response_model=WorkoutResponse)
async def get_workout(key: WorkoutKey, user: CurrentUser, equipment: Equipment = "gym") -> WorkoutResponse:
    """Strength session A or B, with the exercises for the chosen equipment."""
    session_info = library.WORKOUT_SESSIONS[key]
    notes = [library.WORKOUT_NOTES[n] for n in (equipment, f"{key}:{equipment}") if n in library.WORKOUT_NOTES]
    return WorkoutResponse(
        key=key,
        equipment=equipment,
        source_id="exercise",
        source_page=session_info["source_page"],
        source_minutes=library.WORKOUT_SOURCE_MINUTES,
        warmup=library.WORKOUT_WARMUP,
        exercises=[
            WorkoutExercise(
                title=row["title"],
                prescription=row["prescription"],
                exercise_id=row["exerciseId"],
                thumbnail_url=_thumbnail(library.exercises()[row["exerciseId"]]["imageIds"]),
            )
            for row in library.workouts()[key][equipment]
        ],
        complementary=session_info["complementary"],
        cooldown=session_info["cooldown"],
        notes=notes,
    )


@router.get("/supplements", response_model=list[SupplementItem])
async def list_supplements(user: CurrentUser) -> list[SupplementItem]:
    """Supplements and functional drinks people can record as already taking."""
    return [_supplement(s) for s in library.supplements().values()]


@router.get("/supplements/{supplement_id}", response_model=SupplementItem)
async def get_supplement(supplement_id: str, user: CurrentUser) -> SupplementItem:
    """One supplement card, with its evidence grade and cautions."""
    item = library.supplements().get(supplement_id)
    if not item:
        raise _not_found("Supplement")
    return _supplement(item)


@router.get("/sources", response_model=list[SourceSummary])
async def list_sources(user: CurrentUser) -> list[SourceSummary]:
    """Source documents (PDFs) the content comes from."""
    return [
        SourceSummary(
            id=s["id"],
            filename=s["filename"],
            title=s["title"],
            kind=s["kind"],
            page_count=s["pageCount"],
            recipe_count=sum(r["sourceId"] == s["id"] for r in library.recipes().values()),
            exercise_count=sum(e["sourceId"] == s["id"] for e in library.exercises().values()),
        )
        for s in library.sources().values()
    ]


@router.get("/sources/{source_id}/pages/{page}", response_model=SourcePage)
async def get_source_page(source_id: str, page: int, user: CurrentUser) -> SourcePage:
    """Extracted text and images of one page (1-based)."""
    source = library.sources().get(source_id)
    if not source:
        raise _not_found("Source")
    if not 1 <= page <= source["pageCount"]:
        raise _not_found("Page")
    content = source["pages"][page - 1]
    return SourcePage(
        source_id=source_id,
        page=page,
        page_count=source["pageCount"],
        text=content["text"],
        images=_images(content["imageIds"]),
    )


@router.get("/evidence", response_model=list[EvidenceItem])
async def list_evidence(user: CurrentUser) -> list[EvidenceItem]:
    """References behind Eden's recommendations."""
    return [EvidenceItem(**e) for e in library.evidence().values()]


@router.get("/evidence/{evidence_id}", response_model=EvidenceItem)
async def get_evidence(evidence_id: str, user: CurrentUser) -> EvidenceItem:
    """One reference."""
    item = library.evidence().get(evidence_id)
    if not item:
        raise _not_found("Reference")
    return EvidenceItem(**item)
