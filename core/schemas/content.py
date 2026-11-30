"""Content library response schemas (recipes, exercises, workouts, supplements, sources, references)."""
from typing import Literal

from pydantic import BaseModel

MealSlot = Literal["breakfast", "lunch", "snack", "dinner"]
ExerciseCategory = Literal["gym", "home", "cardio", "mobility", "core"]
Equipment = Literal["gym", "home"]
WorkoutKey = Literal["A", "B"]
Range = list[float]  # [min, max]


class Image(BaseModel):
    """Image in the media storage."""
    id: str
    url: str
    thumbnail_url: str


class Nutrition(BaseModel):
    """Values declared by the source, as [min, max] per serving. Null when the source gives none."""
    kcal: Range | None
    protein: Range | None
    fat: Range | None
    carbs: Range | None


class AllergenEvidence(BaseModel):
    """Ingredient that triggered an allergen tag."""
    allergen: str
    relation: str  # contains, conditional, toVerify
    trigger: str


class RecipeAllergens(BaseModel):
    """EU Regulation 1169/2011 Annex II allergens. Kitchen cross-contact is not covered."""
    contains: list[str]
    conditional: list[str]  # Optional ingredients or variants
    to_verify: list[str]  # Depends on the product used (e.g. plant drink, protein powder)
    evidence: list[AllergenEvidence]


class ExclusionReason(BaseModel):
    """Why a recipe does not fit the user's food preferences."""
    reason: str  # diet, allergen, other_allergy, disliked_ingredient
    detail: str  # Diet key, allergen key or ingredient term
    relation: str | None = None  # For allergens: contains, conditional, toVerify


class Compatibility(BaseModel):
    """Fit with the current user's diet, allergies and dislikes."""
    compatible: bool
    reasons: list[ExclusionReason]


class RecipeSummary(BaseModel):
    """Recipe card."""
    id: str
    title: str
    category: str  # breakfast, lunch, snack, dinner, main (lunch or dinner)
    source_id: str
    page: int
    minutes: int | None  # Published time, if any
    active_minutes: int  # Time reserved in the agenda
    diet: str  # Most restrictive diet it satisfies: varied, pescetarian, vegetarian, vegan
    allergens: list[str]  # Allergens it contains; see the detail for conditional and to_verify
    kcal: Range | None
    auto_eligible: bool  # Can be picked automatically by the plan
    requires_airfryer: bool
    thumbnail_url: str | None


class RecipeDetail(RecipeSummary):
    """Full recipe with ingredients, steps and declared nutrition."""
    source_title: str
    pages: list[int]
    ingredients: list[str]
    steps: list[str]
    nutrition: Nutrition
    serving_basis: str | None
    warnings: list[str]
    requires_advance_prep: bool  # Needs resting, chilling or advance preparation
    allergen_info: RecipeAllergens
    compatibility: Compatibility | None  # None until onboarding is completed
    images: list[Image]


class RecipeListResponse(BaseModel):
    """Paginated recipes."""
    total: int
    items: list[RecipeSummary]


class ExerciseSummary(BaseModel):
    """Exercise card."""
    id: str
    title: str
    category: str
    page: int
    thumbnail_url: str | None


class ExerciseMethod(BaseModel):
    """Step-by-step instructions; some exercises describe two variants."""
    variant: str | None
    steps: list[str]


class ExerciseDetail(ExerciseSummary):
    """Exercise sheet from the source document."""
    series: str | None
    rest: str | None
    objective: str
    methods: list[ExerciseMethod]
    level: str | None
    easier: str | None
    harder: str | None
    description: str  # Source text, kept for provenance
    images: list[Image]


class WorkoutExercise(BaseModel):
    """One exercise in a strength session."""
    title: str
    prescription: str
    exercise_id: str
    thumbnail_url: str | None


class WorkoutResponse(BaseModel):
    """Strength session A or B for the chosen equipment."""
    key: WorkoutKey
    equipment: Equipment
    source_id: str
    source_page: int
    source_minutes: int  # Duration estimated by the source document
    warmup: str
    exercises: list[WorkoutExercise]
    complementary: str
    cooldown: str
    notes: list[str]


class EvidenceSource(BaseModel):
    label: str
    url: str


class EvidenceItem(BaseModel):
    """Scientific or public health reference behind a recommendation."""
    id: str
    title: str
    strength: str  # Type and scope of the evidence
    summary: str
    limits: str  # How Eden interprets it, and its limits
    sources: list[EvidenceSource]


class SupplementNutrition(BaseModel):
    kcal: float
    protein: float


class SupplementEvidence(BaseModel):
    grade: Literal["strong", "moderate", "limited", "insufficient"]
    use: str  # The use the grade refers to
    summary: str
    limits: str


class SupplementItem(BaseModel):
    """
    A supplement or functional drink people already take. Eden records it, never prescribes it.

    review_status is draft until a pharmacist or dietitian has reviewed the card.
    """
    id: str
    title: str
    category: Literal["protein", "performance", "micronutrient", "botanical", "beverage"]
    serving: str
    nutrition: SupplementNutrition | None  # Per serving, when it adds energy or protein worth counting
    caffeine_mg: float
    breaks_fast: bool  # Adds energy, so it ends a fast; black coffee or tea does not
    diet: str
    allergens: list[str]
    cautions: list[str]  # Health flags under which it should be agreed with a professional
    caution_text: str | None
    evidence: SupplementEvidence
    sources: list[EvidenceSource]
    review_status: Literal["draft", "reviewed"]


class SourceSummary(BaseModel):
    """Source document (PDF) the content comes from."""
    id: str
    filename: str
    title: str
    kind: str
    page_count: int
    recipe_count: int
    exercise_count: int


class SourcePage(BaseModel):
    """Text and images of one page of a source document."""
    source_id: str
    page: int
    page_count: int
    text: str
    images: list[Image]
