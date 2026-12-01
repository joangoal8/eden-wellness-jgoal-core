"""Wellness profile (onboarding questionnaire) request/response schemas."""
from datetime import datetime
from typing import Annotated, Any, Literal

from pydantic import BaseModel, ConfigDict, Field, create_model, field_validator, model_validator

from core.content import onboarding as catalog

ClockTime = Annotated[str, Field(pattern=r"^([01]\d|2[0-3]):[0-5]\d$", examples=["08:30"])]
DayIndex = Annotated[int, Field(ge=0, le=6)]

# Literal types built from the catalog keys so validation and options never drift apart
GoalKey = Literal[tuple(catalog.GOALS)]
BarrierKey = Literal[tuple(catalog.BARRIERS)]
ValueKey = Literal[tuple(catalog.VALUES)]
HealthFlagKey = Literal[tuple(catalog.HEALTH_FLAGS)]
AllergenCode = Literal[tuple(catalog.ALLERGENS)]
IngredientTerm = Annotated[str, Field(min_length=2, max_length=40)]
BodyGoalKey = Literal[tuple(catalog.BODY_GOALS)]

DAY_LIST_FIELDS = (
    "strength_days", "cardio_days", "prep_days", "learn_days",
    "connection_days", "focus_days", "sauna_days", "cold_days", "work_days",
)


def _minutes(value: str) -> int:
    hours, minutes = value.split(":")
    return int(hours) * 60 + int(minutes)


class WellnessAnswers(BaseModel):
    """
    Full onboarding questionnaire. Defaults match a fresh profile in the prototype.

    Body data is optional: without age, weight and height there are no nutrition estimates.
    """
    model_config = ConfigDict(extra="forbid")

    # Step 1 · Priorities
    name: str | None = Field(default=None, max_length=30)
    goals: list[GoalKey] = Field(min_length=1, max_length=catalog.MAX_GOALS)
    intent: str = Field(default="", max_length=220)

    # Step 2 · Starting point
    age: int | None = Field(default=None, ge=1, le=110)
    weight: float | None = Field(default=None, ge=20, le=300)
    height: float | None = Field(default=None, ge=100, le=230)
    coefficient: Literal[tuple(catalog.COEFFICIENTS)] = "range"
    body_goal: BodyGoalKey = "maintain"
    experience: Literal[tuple(catalog.EXPERIENCE)] = "new"
    phase: Literal[tuple(catalog.PHASES)] = "starting"
    health_flags: list[HealthFlagKey] = Field(default_factory=list)

    # Step 3 · Schedule
    rhythm: Literal[tuple(catalog.RHYTHMS)] = "fixed"
    wake: ClockTime = "08:00"
    bed: ClockTime = "00:00"
    work_start: ClockTime = "09:30"
    work_end: ClockTime = "18:00"
    work_days: list[DayIndex] = Field(default_factory=lambda: [0, 1, 2, 3, 4])

    # Step 4 · Minutes available for routines, Monday to Sunday
    capacity: list[Annotated[int, Field(ge=0, le=360)]] = Field(
        default_factory=lambda: [60, 60, 60, 60, 60, 90, 90], min_length=7, max_length=7
    )

    # Step 5 · Training
    equipment: Literal[tuple(catalog.EQUIPMENT)] = "gym"
    strength_days: list[DayIndex] = Field(default_factory=lambda: [0, 3])
    strength_minutes: int = Field(default=45, ge=30, le=120)
    cardio_days: list[DayIndex] = Field(default_factory=lambda: [1, 4, 5])
    cardio_minutes: int = Field(default=30, ge=15, le=120)
    cardio_intensity: Literal[tuple(catalog.CARDIO_INTENSITIES)] = "moderate"
    cardio_mode: Literal[tuple(catalog.CARDIO_MODES)] = "walkcycle"
    transition_minutes: int = Field(default=10, ge=0, le=45)

    # Step 6 · Food. Recipes are excluded for any allergen they contain, may contain or need verifying
    diet: Literal[tuple(catalog.DIETS)] = "varied"
    allergens: list[AllergenCode] = Field(default_factory=list)
    other_allergies: list[IngredientTerm] = Field(default_factory=list, max_length=catalog.MAX_OTHER_ALLERGIES)
    disliked_ingredients: list[IngredientTerm] = Field(
        default_factory=list, max_length=catalog.MAX_DISLIKED_INGREDIENTS
    )
    activity_factor: Literal[1.4, 1.6, 1.8] = 1.4
    prep_days: list[DayIndex] = Field(default_factory=lambda: [5, 6])
    prep_minutes: int = Field(default=45, ge=15, le=120)
    breakfast_time: ClockTime = "08:30"
    lunch_time: ClockTime = "12:30"
    snack_time: ClockTime = "17:00"
    dinner_time: ClockTime = "20:30"
    snack_enabled: bool = True
    lunch_break: Literal[30, 45, 60, 75, 90] = 60
    meal_eat_minutes: Literal[15, 20, 25, 30, 40] = 25
    lunch_prep: Literal[tuple(catalog.LUNCH_PREP)] = "cook"
    airfryer: bool = False

    # Step 7 · Mind, learning and connection
    values: list[ValueKey] = Field(min_length=1, max_length=catalog.MAX_VALUES)
    barriers: list[BarrierKey] = Field(default_factory=list, max_length=catalog.MAX_BARRIERS)
    inspiration: Literal[tuple(catalog.INSPIRATIONS)] = "own"
    books: str = Field(default="", max_length=250)
    learning: Literal[tuple(catalog.LEARNING_STYLES)] = "read"
    tone: Literal[tuple(catalog.TONES)] = "kind"
    learn_days: list[DayIndex] = Field(default_factory=lambda: [0, 2, 4])
    learn_minutes: int = Field(default=15, ge=5, le=120)
    connection_days: list[DayIndex] = Field(default_factory=lambda: [1, 3, 6])
    connection_minutes: int = Field(default=20, ge=5, le=120)
    focus_days: list[DayIndex] = Field(default_factory=lambda: [0, 2, 4])
    focus_minutes: int = Field(default=60, ge=25, le=120)
    focus_block: Literal[45, 60, 90, 120, 150, 180] = 180

    # Step 8 · Optional practices (recorded, never recommended)
    track_meals: bool = False
    first_meal: ClockTime = "08:30"
    last_meal: ClockTime = "20:30"
    sauna: bool = False
    sauna_days: list[DayIndex] = Field(default_factory=lambda: [6])
    sauna_minutes: float = Field(default=15, ge=1, le=30)
    cold: bool = False
    cold_days: list[DayIndex] = Field(default_factory=lambda: [1, 3])
    cold_minutes: Literal[0.5, 1, 2, 3] = 1
    protocol_known: bool = False

    # Baseline perception, used as the default for daily check-ins
    energy: int = Field(default=7, ge=1, le=10)
    rest: Literal[tuple(catalog.REST_LEVELS)] = "ok"

    # Adjusted by weekly reviews: 0.5 halves complementary routines
    extra_scale: Literal[0.5, 1] = 1

    @field_validator("name")
    @classmethod
    def strip_name(cls, value: str | None) -> str | None:
        value = (value or "").strip()
        return value or None

    @field_validator("other_allergies", "disliked_ingredients", mode="before")
    @classmethod
    def clean_terms(cls, value: list) -> list:
        """Trim and drop duplicate ingredient terms, ignoring case."""
        if not isinstance(value, list):
            return value
        terms = {}
        for term in value:
            term = term.strip() if isinstance(term, str) else term
            terms.setdefault(term.lower() if isinstance(term, str) else term, term)
        return list(terms.values())

    @field_validator("goals", "values", "barriers", "health_flags", "allergens", *DAY_LIST_FIELDS)
    @classmethod
    def unique(cls, value: list) -> list:
        """Drop duplicates; days are also sorted."""
        unique_items = list(dict.fromkeys(value))
        return sorted(unique_items) if unique_items and isinstance(unique_items[0], int) else unique_items

    @model_validator(mode="after")
    def check_schedule(self) -> "WellnessAnswers":
        if self.wake == self.bed:
            raise ValueError("wake and bed must be different times")
        if self.rhythm == "fixed":
            # Same overlap rule as the prototype: work must fit between waking up and going to bed
            wake = _minutes(self.wake)
            bed = _minutes(self.bed)
            if bed <= wake:
                bed += 1440
            start = _minutes(self.work_start)
            if start < wake:
                start += 1440
            length = (_minutes(self.work_end) - _minutes(self.work_start)) % 1440
            if length > 0 and start + length > bed:
                raise ValueError("work overlaps the rest period; fix the hours or choose another rhythm")
        if self.track_meals and self.first_meal == self.last_meal:
            raise ValueError("first_meal and last_meal must differ when track_meals is enabled")
        return self

    @property
    def needs_professional_review(self) -> bool:
        """Health flags or minors: no automatic energy or protein targets."""
        return bool(self.health_flags) or (self.age is not None and self.age < 18)


# Every field optional: the patch is merged into the stored answers and the result is validated as a whole
WellnessAnswersPatch = create_model(
    "WellnessAnswersPatch",
    __config__=ConfigDict(extra="forbid"),
    **{name: (field.annotation | None, None) for name, field in WellnessAnswers.model_fields.items()},
)


class WellnessProfileResponse(BaseModel):
    """Stored questionnaire with derived safety flags."""
    answers: WellnessAnswers
    schema_version: int
    needs_professional_review: bool
    created_at: datetime
    updated_at: datetime


class OptionItem(BaseModel):
    """One selectable option."""
    key: str
    label: str
    description: str | None = None
    icon: str | None = None
    pillar: str | None = None


class OnboardingOptionsResponse(BaseModel):
    """Everything the app needs to render the questionnaire."""
    days: list[str]
    pillars: list[OptionItem]
    goals: list[OptionItem]
    barriers: list[OptionItem]
    values: list[OptionItem]
    inspirations: list[OptionItem]
    health_flags: list[OptionItem]
    allergens: list[OptionItem]
    body_goals: list[OptionItem]
    rhythms: list[OptionItem]
    coefficients: list[OptionItem]
    experience: list[OptionItem]
    phases: list[OptionItem]
    cardio_modes: list[OptionItem]
    cardio_intensities: list[OptionItem]
    diets: list[OptionItem]
    activity_factors: list[OptionItem]
    learning_styles: list[OptionItem]
    tones: list[OptionItem]
    rest_levels: list[OptionItem]
    equipment: list[OptionItem]
    lunch_prep: list[OptionItem]
    limits: dict[str, int]
    defaults: dict[str, Any]
