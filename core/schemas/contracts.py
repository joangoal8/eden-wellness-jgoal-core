"""
Mirror of the app's contracts (eden-wellness-jgoal-app, packages/contracts), the source of truth.

Same field names (camelCase on the wire), bounds, enums, defaults and refinements as the zod schemas.
tests/test_contracts.py compares these models with the app's JSON Schema export so they cannot drift:
re-export it with scripts/app_parity/export_contracts.mts whenever the app's contracts change.
"""
from datetime import date, datetime
from typing import Annotated, ClassVar, Literal
from uuid import UUID

from pydantic import (
    AfterValidator,
    BaseModel,
    BeforeValidator,
    ConfigDict,
    Field,
    StringConstraints,
    model_serializer,
    model_validator,
)
from pydantic.alias_generators import to_camel

from core.domain.time import is_clock_time

GOALS = ("energy", "sleep", "consistency", "clarity", "growth", "connection")
HEALTH_FLAGS = ("injury", "medical", "medication", "pregnancy", "eating", "review")
ALLERGENS = (
    "gluten", "crustaceans", "eggs", "fish", "peanuts", "soy", "milk",
    "tree_nuts", "celery", "mustard", "sesame", "sulphites", "lupin", "molluscs",
)
DIETS = ("varied", "pescetarian", "vegetarian", "vegan")
MEAL_SLOTS = ("breakfast", "lunch", "snack", "dinner")
WORK_TASK_KINDS = ("focus", "meeting", "admin", "other")
LIFE_AREAS = ("body", "mind", "spirit", "work", "relationships")
SUPPLEMENT_ANCHORS = (*MEAL_SLOTS, "training", "wake", "after_wake", "clock")
# Mirror JOURNAL_LIMITS and JOURNAL_SHARE_LIMITS in the app's domain: one diary entry, and what the coach may
# read of the diary in one turn
JOURNAL_LIMITS = {"text": 4000, "gratitude": 3, "gratitude_text": 200}
JOURNAL_SHARE_LIMITS = {"days": 14, "entries": 10, "chars": 600}
JOURNAL_MAX_ENTRIES = 3660  # One entry a day: ten years of diary

# Versioned so a change in the privacy text forces a new explicit consent (GDPR art. 9)
CONSENT_VERSION = "2026-11-30.2"
CONSENT_PURPOSES = ("health_data_processing", "ai_coach")
# What the coach needs to run. The diary is part of what the coach reads, under ai_coach
COACH_PURPOSES = ("health_data_processing", "ai_coach")


def _clock(value: str) -> str:
    if not is_clock_time(value):
        raise ValueError("Expected HH:mm")
    return value


def _unique_sorted(values: list[int]) -> list[int]:
    return sorted(set(values))


Clock = Annotated[str, AfterValidator(_clock)]
DayIndex = Annotated[int, Field(ge=0, le=6)]
Days = Annotated[list[DayIndex], Field(max_length=7), AfterValidator(_unique_sorted)]
Number = int | float  # zod number: keeps 60 as an int and 0.5 as a float


class Contract(BaseModel):
    """camelCase on the wire, snake_case in Python. Unknown keys are dropped, as zod does."""
    model_config = ConfigDict(alias_generator=to_camel, populate_by_name=True, extra="ignore")
    # Fields zod marks `.optional()`: absent when unset, never null, which zod would reject
    omit_when_unset: ClassVar[frozenset[str]] = frozenset()

    @model_serializer(mode="wrap")
    def _omit_unset(self, handler):
        data = handler(self)
        for name in self.omit_when_unset:
            if getattr(self, name) is None:
                data.pop(name, None)
                data.pop(to_camel(name), None)
        return data

    def to_engine(self) -> dict:
        """The plain camelCase dict the domain engine works on."""
        return self.model_dump(mode="json", by_alias=True)


def _routine(minimum: float, maximum: float):
    return Annotated[Number, Field(ge=minimum, le=maximum)]


class Work(Contract):
    days: Days
    start: Clock
    end: Clock
    lunch_break_minutes: int = Field(ge=15, le=120)


class MealTimes(Contract):
    breakfast: Clock
    lunch: Clock
    snack: Clock
    dinner: Clock


class MealPrep(Contract):
    style: Literal["fresh", "batch"]
    days: Annotated[Days, AfterValidator(lambda days: _max_three(days))]

    @model_validator(mode="after")
    def batch_needs_days(self) -> "MealPrep":
        if self.style == "batch" and not self.days:
            raise ValueError("Batch cooking needs at least one day")
        return self


def _max_three(days: list[int]) -> list[int]:
    if len(days) > 3:
        raise ValueError("At most three batch-cooking days")
    return days


class Meals(Contract):
    times: MealTimes
    snack_enabled: bool
    eat_minutes: int = Field(ge=10, le=60)
    lunch_prep: Literal["cook", "packed"]
    prep: MealPrep = Field(default_factory=lambda: MealPrep(style="fresh", days=[2, 6]))


class Body(Contract):
    age: int | None = Field(ge=13, le=110)
    weight_kg: Number | None = Field(ge=20, le=300)
    height_cm: Number | None = Field(ge=100, le=230)
    coefficient: Literal["male", "female", "range"]
    goal: Literal["maintain", "muscle", "fatloss", "fitness"]
    activity_factor: Literal[1.4, 1.6, 1.8]


class SupplementDose(Contract):
    """One moment of the day a supplement is taken; `clock` needs its own time, and only it has one."""
    anchor: Literal[SUPPLEMENT_ANCHORS]
    servings: Number = Field(ge=0.25, le=10)
    time: Clock | None = None
    omit_when_unset = frozenset({"time"})

    @model_validator(mode="after")
    def time_only_for_clock(self) -> "SupplementDose":
        if (self.anchor == "clock") != (self.time is not None):
            raise ValueError("A set time needs a time, and only it")
        return self


def _legacy_single_dose(value):
    """The first version stored one dose per supplement (`servings` + `anchor`); it is read as a single dose."""
    if not isinstance(value, dict) or "doses" in value:
        return value
    rest = {key: item for key, item in value.items() if key not in ("servings", "anchor")}
    return {**rest, "doses": [{"anchor": value.get("anchor"), "servings": value.get("servings")}]}


def _one_dose_per_moment(doses: list[SupplementDose]) -> list[SupplementDose]:
    if len({dose.anchor for dose in doses}) != len(doses):
        raise ValueError("One dose per moment of the day")
    return doses


class _StackItem(Contract):
    """A supplement the person already takes. Ids are checked against the catalog where they are used."""
    supplement_id: str = Field(min_length=1, max_length=40)
    days: Days
    doses: Annotated[list[SupplementDose], Field(min_length=1, max_length=5), AfterValidator(_one_dose_per_moment)]


StackItem = Annotated[_StackItem, BeforeValidator(_legacy_single_dose)]


class Recurrence(Contract):
    frequency: Literal["daily", "weekly", "monthly"]
    interval: int = Field(ge=1, le=12)
    days: Days
    start_date: date
    until: date | None = None
    omit_when_unset = frozenset({"until"})


class Commitment(Contract):
    """Something the person does regularly outside Eden (a class, a meeting): fixed, and planned around."""
    id: str = Field(min_length=1, max_length=40)
    title: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=60)]
    start: Clock
    end: Clock
    recurrence: Recurrence
    exceptions: list[date] = Field(max_length=400)

    @model_validator(mode="after")
    def has_a_length_and_a_day(self) -> "Commitment":
        if self.start == self.end:
            raise ValueError("A commitment needs a start and an end")
        if self.recurrence.frequency == "weekly" and not self.recurrence.days:
            raise ValueError("Weekly repetition needs a day")
        return self


class Fasting(Contract):
    enabled: bool
    days: Days
    first_meal: Clock
    last_meal: Clock

    @model_validator(mode="after")
    def window_needs_two_times(self) -> "Fasting":
        if self.enabled and self.first_meal == self.last_meal:
            raise ValueError("The eating window needs two different times")
        return self


class Routine(Contract):
    days: Days
    minutes: Number


def routine_model(name: str, minimum: float, maximum: float, **extra):
    """A routine with its own bounds on minutes, as the app's `routine(min, max)`."""
    from pydantic import create_model

    return create_model(name, __base__=Contract, days=(Days, ...), minutes=(_routine(minimum, maximum), ...), **extra)


StrengthRoutine = routine_model("StrengthRoutine", 30, 120)
CardioRoutine = routine_model(
    "CardioRoutine", 15, 120,
    intensity=(Literal["light", "moderate", "vigorous"], ...),
    mode=(Literal["walkcycle", "cycle", "swim", "elliptical"], ...),
)
PrepRoutine = routine_model("PrepRoutine", 15, 120)
LearningRoutine = routine_model("LearningRoutine", 5, 120)
ConnectionRoutine = routine_model("ConnectionRoutine", 5, 120)
FocusRoutine = routine_model("FocusRoutine", 25, 240)
SaunaRoutine = routine_model("SaunaRoutine", 1, 30, enabled=(bool, ...))
ColdRoutine = routine_model("ColdRoutine", 0.5, 3, enabled=(bool, ...))


class Routines(Contract):
    strength: StrengthRoutine
    cardio: CardioRoutine
    prep: PrepRoutine
    learning: LearningRoutine
    connection: ConnectionRoutine
    focus: FocusRoutine
    sauna: SaunaRoutine
    cold: ColdRoutine
    practice_known: bool  # The person confirms sauna or cold exposure is already an established habit


class Profile(Contract):
    """Everything the planner needs about a person."""
    name: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=30)]
    goals: list[Literal[GOALS]] = Field(min_length=1, max_length=2)
    rhythm: Literal["fixed", "variable", "shifts"]
    experience: Literal["new", "some", "established"]
    preferred_window: Literal["morning", "midday", "evening", "split"]
    wake: Clock
    bed: Clock
    work: Work
    meals: Meals
    body: Body
    commitments: list[Commitment] = Field(default_factory=list, max_length=50)
    supplements: list[StackItem] = Field(default_factory=list, max_length=30)
    fasting: Fasting = Field(default_factory=lambda: Fasting(enabled=False, days=[], first_meal="12:00", last_meal="20:00"))
    health_flags: list[Literal[HEALTH_FLAGS]]
    diet: Literal[DIETS]
    allergens: list[Literal[ALLERGENS]]
    equipment: Literal["gym", "home"]
    has_airfryer: bool
    daily_capacity: list[Annotated[int, Field(ge=0, le=360)]] = Field(min_length=7, max_length=7)
    transition_minutes: int = Field(ge=0, le=45)
    complement_scale: Literal[0.5, 1]
    routines: Routines


DayKey = Annotated[str, StringConstraints(max_length=1)]


class WorkTask(Contract):
    id: str = Field(min_length=1, max_length=40)
    title: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=120)]
    kind: Literal[WORK_TASK_KINDS]
    minutes: int = Field(ge=5, le=720)
    start: Clock | None = None
    omit_when_unset = frozenset({"start"})


class WorkHours(Contract):
    start: Clock
    end: Clock


class PersonalEvent(Contract):
    """A one-off appointment or meeting on one day of the week."""
    id: str = Field(min_length=1, max_length=40)
    day: DayIndex
    title: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=60)]
    start: Clock
    end: Clock

    @model_validator(mode="after")
    def has_a_length(self) -> "PersonalEvent":
        if self.start == self.end:
            raise ValueError("A commitment needs a start and an end")
        return self


class PlanAdjustments(Contract):
    """A person's changes to one week. Keys are `${dayIndex}:${slot}` or `${dayIndex}:${blockId}`."""
    light_days: list[DayIndex] | None = Field(default=None, max_length=7)
    meal_choices: dict[Annotated[str, StringConstraints(max_length=16)], Annotated[str, StringConstraints(max_length=40)]] | None = None
    meal_portions: dict[Annotated[str, StringConstraints(max_length=16)], Annotated[Number, Field(ge=0.5, le=3)]] | None = None
    schedule_overrides: dict[Annotated[str, StringConstraints(max_length=40)], Clock] | None = None
    # One-day edits: a shorter length, skipping a block, extra personal minutes, a meal at another time
    duration_overrides: dict[Annotated[str, StringConstraints(max_length=40)], Annotated[int, Field(ge=1, le=240)]] | None = None
    skipped_blocks: list[Annotated[str, StringConstraints(max_length=40)]] | None = Field(default=None, max_length=100)
    extra_minutes: dict[DayKey, Annotated[int, Field(ge=0, le=240)]] | None = None
    meal_times: dict[Annotated[str, StringConstraints(max_length=16)], Clock] | None = None
    # The work the person planned for a day, in their order, and different hours on one day (null: not working)
    work_tasks: dict[DayKey, Annotated[list[WorkTask], Field(max_length=30)]] | None = None
    work_hours: dict[DayKey, WorkHours | None] | None = None
    events: list[PersonalEvent] | None = Field(default=None, max_length=70)
    # Every field is optional in the app: an unset one is absent (a day off inside work_hours stays null)
    omit_when_unset = frozenset({
        "light_days", "meal_choices", "meal_portions", "schedule_overrides", "duration_overrides", "skipped_blocks",
        "extra_minutes", "meal_times", "work_tasks", "work_hours", "events",
    })


class CheckIn(Contract):
    date: date
    energy: int = Field(ge=1, le=10)
    rest: Literal["low", "ok", "good"]


class WeeklyReview(Contract):
    week_start: date
    ease: Literal["hard", "ok", "easy"]
    next: Literal["simplify", "maintain", "grow"]
    note: Annotated[str, StringConstraints(strip_whitespace=True, max_length=500)]
    completed_blocks: int = Field(ge=0)
    total_blocks: int = Field(ge=0)
    # How each part of life felt this week, 1-10: the balance wheel. Optional, and any area may be left out
    balance: dict[Literal[LIFE_AREAS], Annotated[int, Field(ge=1, le=10)]] | None = None
    omit_when_unset = frozenset({"balance"})


class ConsentDecision(Contract):
    purpose: Literal[CONSENT_PURPOSES]
    version: str = Field(max_length=20)
    granted: bool


class JournalEntry(Contract):
    """One day of the diary, as kept in the account. Entries sent before 2026-11-30.2 may carry a `private` flag, now ignored."""
    id: str = Field(min_length=1, max_length=64)
    date: date
    gratitude: list[Annotated[str, StringConstraints(max_length=JOURNAL_LIMITS["gratitude_text"])]] = Field(
        max_length=JOURNAL_LIMITS["gratitude"]
    )
    text: str = Field(max_length=JOURNAL_LIMITS["text"])
    areas: list[Literal[LIFE_AREAS]] = Field(max_length=len(LIFE_AREAS))
    prompt_id: str | None = Field(default=None, max_length=64)
    updated_at: datetime
    omit_when_unset = frozenset({"prompt_id"})


class UserState(Contract):
    """The document the app syncs: profile and everything the person recorded. Last write wins on updatedAt."""
    profile: Profile
    adjustments: dict[date, PlanAdjustments]  # Keyed by week start
    completions: dict[date, Annotated[list[Annotated[str, StringConstraints(max_length=40)]], Field(max_length=40)]]
    check_ins: list[CheckIn] = Field(max_length=800)
    reviews: list[WeeklyReview] = Field(max_length=120)
    # Absent in documents stored before the diary was kept in the account
    journal: list[JournalEntry] | None = Field(default=None, max_length=JOURNAL_MAX_ENTRIES)
    updated_at: datetime
    omit_when_unset = frozenset({"journal"})


class SharedJournalEntry(Contract):
    date: date
    gratitude: list[Annotated[str, StringConstraints(max_length=200)]] = Field(max_length=3)
    text: str = Field(max_length=JOURNAL_SHARE_LIMITS["chars"] + 1)
    areas: list[Literal[LIFE_AREAS]] = Field(max_length=len(LIFE_AREAS))
    truncated: bool


# The recent diary the coach can read for one turn, sent with the message under the coach consent. The coach reads
# only this excerpt, never the stored diary
JournalShare = Annotated[list[SharedJournalEntry], Field(max_length=JOURNAL_SHARE_LIMITS["entries"])]


class CoachMessage(Contract):
    """A message to a coach session (/ai-agents/v1/coach/sessions): the session is named by the path."""
    message: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=2000)]
    date: date
    time_zone: str = Field(max_length=64)
    journal: JournalShare | None = None
    omit_when_unset = frozenset({"journal"})


class CoachRequest(CoachMessage):
    """The deprecated POST /v1/coach/messages, which takes the conversation id from the client."""
    conversation_id: UUID


class CoachSessionSummary(Contract):
    """A coach conversation as listed by GET /ai-agents/v1/coach/sessions."""
    session_id: UUID
    # The first message, shortened; null until a turn has been stored
    title: str | None
    created_at: str
    last_message_at: str


class CoachSessionList(Contract):
    sessions: list[CoachSessionSummary]
    has_more: bool


class CoachSessionMessage(Contract):
    role: Literal["user", "assistant"]
    text: str
    created_at: str


class CoachSessionDetail(CoachSessionSummary):
    """A conversation read back: the text of each turn, as stored (no proposals, citations or safety resources)."""
    messages: list[CoachSessionMessage]


class SetLightDay(Contract):
    type: Literal["set_light_day"]
    date: date
    summary: str = Field(max_length=200)


class MoveBlock(Contract):
    type: Literal["move_block"]
    date: date
    block_id: str = Field(max_length=40)
    time: Clock
    summary: str = Field(max_length=200)


class SwapMeal(Contract):
    type: Literal["swap_meal"]
    date: date
    slot: Literal[MEAL_SLOTS]
    recipe_id: str = Field(max_length=40)
    summary: str = Field(max_length=200)


class SetDuration(Contract):
    """One-day fixes for a conflict: the planner keeps each one within safe bounds."""
    type: Literal["set_duration"]
    date: date
    block_id: str = Field(max_length=40)
    minutes: int = Field(ge=1, le=240)
    summary: str = Field(max_length=200)


class SkipBlock(Contract):
    type: Literal["skip_block"]
    date: date
    block_id: str = Field(max_length=40)
    summary: str = Field(max_length=200)


class ExtendTime(Contract):
    type: Literal["extend_time"]
    date: date
    minutes: int = Field(ge=5, le=120)
    summary: str = Field(max_length=200)


ProposedChange = Annotated[
    SetLightDay | MoveBlock | SwapMeal | SetDuration | SkipBlock | ExtendTime, Field(discriminator="type")
]


class CrisisResource(Contract):
    label: str
    phone: str


class SessionEvent(Contract):
    type: Literal["session"]
    session_id: UUID


class TextEvent(Contract):
    type: Literal["text"]
    delta: str


class ToolEvent(Contract):
    type: Literal["tool"]
    name: str


class CitationEvent(Contract):
    type: Literal["citation"]
    evidence_id: str


class ProposalEvent(Contract):
    type: Literal["proposal"]
    change: ProposedChange


class SafetyEvent(Contract):
    type: Literal["safety"]
    level: Literal["crisis", "medical_urgent"]
    resources: list[CrisisResource]


class DoneEvent(Contract):
    type: Literal["done"]


class ErrorEvent(Contract):
    type: Literal["error"]
    code: Literal["unavailable", "rate_limited", "consent_required"]


# Server-sent events of a coach turn: the sessions API opens each stream with `session`; /v1/coach/messages never sends it
CoachEvent = Annotated[
    SessionEvent | TextEvent | ToolEvent | CitationEvent | ProposalEvent | SafetyEvent | DoneEvent | ErrorEvent,
    Field(discriminator="type"),
]
