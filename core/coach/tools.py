"""
The coach's tools (as the app's apps/api/src/coach/tools.ts): same names, descriptions, input schemas
and results, so both servers give the model the same view of the person's plan.

Plans, profiles and recipes are the engine's camelCase dicts. Tool results drop the keys the app leaves
undefined, so they serialize like JSON.stringify.
"""
import re
from dataclasses import dataclass
from typing import Annotated, Any, Callable, Literal

from pydantic import AfterValidator, BaseModel, Field, TypeAdapter, ValidationError, create_model

from core.coach.changes import apply_change, day_index_of
from core.content import library
from core.domain.nutrition import estimate_nutrition, meal_totals
from core.domain.planner import plan_week, weekly_metrics
from core.domain.recipes import is_recipe_compatible
from core.domain.safety import screen_text
from core.domain.supplements import supplement_concerns
from core.domain.time import add_days, minutes_to_clock, monday_of
from core.schemas.contracts import ProposedChange

SLOTS = ("breakfast", "lunch", "snack", "dinner")
MAX_RECIPE_RESULTS = 8
MAX_PLANNING_HORIZON_DAYS = 28
ISO_DATE = re.compile(r"^\d{4}-\d{2}-\d{2}$")
PROPOSED_CHANGE = TypeAdapter(ProposedChange)


@dataclass(frozen=True)
class CoachTool:
    name: str
    description: str
    # Strict JSON Schema sent to the API; `input_model` re-checks the bounds strict schemas cannot carry
    input_schema: dict[str, Any]
    input_model: type[BaseModel]
    execute: Callable[[dict[str, Any]], Any]

    def parse(self, raw: Any) -> dict[str, Any]:
        """The validated input, or ValueError with what is wrong."""
        try:
            return self.input_model.model_validate(raw).model_dump()
        except ValidationError as error:
            raise ValueError(str(error)) from error


@dataclass(frozen=True)
class ToolContext:
    state: dict  # The UserState document, camelCase
    today: str
    eating_support: bool  # Hides nutrition numbers when someone may be at risk of disordered eating
    journal: list[dict] | None  # Diary entries the person shared for this turn, or None when they did not
    emit: Callable[[dict], None]


def _object(properties: dict[str, Any]) -> dict[str, Any]:
    """A strict object schema: every property required, nothing else allowed."""
    return {"type": "object", "properties": properties, "required": list(properties), "additionalProperties": False}


def _nullable(schema: dict[str, Any]) -> dict[str, Any]:
    return {"anyOf": [schema, {"type": "null"}]}


def _iso_date(value: str) -> str:
    if not ISO_DATE.match(value):
        raise ValueError("Expected YYYY-MM-DD")
    return value


IsoDate = Annotated[str, AfterValidator(_iso_date)]


class WeekPlanInput(BaseModel):
    date: IsoDate


class RecipeSearchInput(BaseModel):
    slot: Literal[SLOTS]
    query: str = Field(max_length=60)
    max_minutes: int = Field(ge=0, le=180)


class ProposalInput(BaseModel):
    type: Literal["set_light_day", "move_block", "swap_meal"]
    date: IsoDate
    block_id: str | None = Field(max_length=40)
    time: str | None = Field(max_length=5)
    slot: Literal[SLOTS] | None
    recipe_id: str | None = Field(max_length=40)
    summary: str = Field(max_length=200)


class NoInput(BaseModel):
    pass


def _enum_input(field: str, values: tuple[str, ...]) -> type[BaseModel]:
    return create_model(f"{field.title()}Input", **{field: (Literal[values], ...)})


def _adjustments_for(state: dict, week_start: str) -> dict:
    return state["adjustments"].get(week_start, {})


def _plan_for(state: dict, date: str, adjustments: dict | None = None) -> dict:
    return plan_week(
        state["profile"],
        list(library.recipes().values()),
        date,
        adjustments if adjustments is not None else _adjustments_for(state, monday_of(date)),
        list(library.supplements().values()),
    )


def _defined(**fields: Any) -> dict[str, Any]:
    """Fields the app sets only when present (undefined in TypeScript, so absent in its JSON)."""
    return {key: value for key, value in fields.items() if value is not None}


def summarize_week(plan: dict, state: dict, eating_support: bool) -> dict:
    recipes, supplements = library.recipes(), library.supplements()
    days = []
    for day in plan["days"]:
        done = state["completions"].get(day["date"], [])
        days.append({
            "date": day["date"],
            "is_light": day["isLight"],
            "free_routine_minutes": max(0, day["capacityMinutes"] - day["usedMinutes"]),
            "sleep_opportunity_hours": day["sleepOpportunityHours"],
            "blocks": [
                {
                    "id": block["id"],
                    "kind": block["kind"],
                    "start": minutes_to_clock(block["start"]),
                    "end": minutes_to_clock(block["end"]),
                    "minutes": block["minutes"],
                    **_defined(
                        recipe=recipes.get(block["recipeId"], {}).get("title") if block.get("recipeId") else None,
                        # The person's own words for work they planned; data, not instructions
                        title=block.get("title"),
                        task_kind=block.get("taskKind"),
                    ),
                    "done": block["id"] in done,
                }
                for block in day["blocks"]
            ],
            "not_placed": [{"id": b["id"], "kind": b["kind"], "reason": b["reason"]} for b in day["unplaced"]],
            "notices": day["notices"],
            # The person's own commitments: fixed, planned around, never moved
            "commitments": [
                {"title": entry["event"]["title"], "start": minutes_to_clock(entry["start"]), "end": minutes_to_clock(entry["end"])}
                for entry in day["timeline"]
                if entry.get("event")
            ],
            "supplements": [
                {
                    "id": item["supplementId"],
                    **_defined(name=supplements.get(item["supplementId"], {}).get("title")),
                    "servings": item["servings"],
                    "with": item["anchor"],
                    "time": None if item["time"] is None else minutes_to_clock(item["time"]),
                    "issues": item["issues"],
                }
                for item in day["supplements"]
            ],
            **({} if eating_support else {"meal_totals": meal_totals(day, recipes)}),
        })
    return {"week_start": plan["weekStart"], "metrics": weekly_metrics(plan), "days": days}


def validate_change(context: ToolContext, change: dict) -> dict:
    """Whether the change still leaves a valid day, re-planned with the change applied."""
    state, today = context.state, context.today
    if change["date"] < today or change["date"] > add_days(today, MAX_PLANNING_HORIZON_DAYS):
        return {"fits": False, "reason": "date_outside_planning_horizon"}
    week_start = monday_of(change["date"])
    updated = apply_change(_adjustments_for(state, week_start), change)
    day = _plan_for(state, change["date"], updated)["days"][day_index_of(change["date"])]

    if change["type"] == "move_block":
        unplaced = next((b for b in day["unplaced"] if b["id"] == change["blockId"]), None)
        if unplaced:
            return {"fits": False, "reason": unplaced["reason"]}
        if not any(b["id"] == change["blockId"] for b in day["blocks"]):
            return {"fits": False, "reason": "unknown_block"}
    if change["type"] == "swap_meal":
        recipe = library.recipes().get(change["recipeId"])
        if not recipe or not is_recipe_compatible(recipe, state["profile"]):
            return {"fits": False, "reason": "recipe_not_compatible"}
        if not any(m["slot"] == change["slot"] and m["recipeId"] == change["recipeId"] for m in day["meals"]):
            return {"fits": False, "reason": "meal_does_not_fit_schedule"}
    return {"fits": True}


def build_coach_tools(context: ToolContext) -> list[CoachTool]:
    state, eating_support, journal, emit = context.state, context.eating_support, context.journal, context.emit
    profile = state["profile"]
    evidence, recipes, supplements = library.evidence(), library.recipes(), library.supplements()
    evidence_ids, supplement_ids = tuple(evidence), tuple(supplements)

    get_week_plan = CoachTool(
        name="get_week_plan",
        description=(
            "Returns the person's scheduled week containing the given date: each day's blocks with times, what could not be "
            "placed and why, free routine minutes, and completion. Call this before discussing or changing their schedule."
        ),
        input_schema=_object({"date": {"type": "string", "description": "Any date in the week, as YYYY-MM-DD."}}),
        input_model=WeekPlanInput,
        execute=lambda args: summarize_week(_plan_for(state, args["date"]), state, eating_support),
    )

    def cite(args: dict) -> dict:
        emit({"type": "citation", "evidenceId": args["topic"]})
        return evidence[args["topic"]]

    get_evidence = CoachTool(
        name="get_evidence",
        description=(
            "Returns the reviewed evidence card for a health topic, with its summary, limits and sources. Call this before "
            "making any claim about what a habit does for health."
        ),
        input_schema=_object({"topic": {"type": "string", "enum": list(evidence_ids)}}),
        input_model=_enum_input("topic", evidence_ids),
        execute=cite,
    )

    def search(args: dict) -> dict:
        terms = library.fold(args["query"]).split()
        slot, max_minutes = args["slot"], args["max_minutes"]
        results = [
            recipe
            for recipe in recipes.values()
            if recipe["autoEligible"]
            and is_recipe_compatible(recipe, profile)
            and (recipe["category"] == slot or (recipe["category"] == "main" and slot in ("lunch", "dinner")))
            and (max_minutes == 0 or recipe["activeMinutes"] <= max_minutes)
            and all(term in library.fold(f"{recipe['title']} {' '.join(recipe['ingredients'])}") for term in terms)
        ][:MAX_RECIPE_RESULTS]
        return {
            "recipes": [
                {
                    "id": recipe["id"],
                    "title": recipe["title"],
                    "minutes": recipe["activeMinutes"],
                    **({} if eating_support else {"nutrition": recipe["nutrition"]}),
                }
                for recipe in results
            ],
            "allergy_filter_active": len(profile["allergens"]) > 0,
        }

    search_recipes = CoachTool(
        name="search_recipes",
        description=(
            "Finds recipes compatible with the person's diet, allergies and equipment for a meal slot. Use an empty query to "
            "browse, and 0 for max_minutes when time is not a constraint."
        ),
        input_schema=_object({
            "slot": {"type": "string", "enum": list(SLOTS)},
            "query": {"type": "string"},
            "max_minutes": {"type": "integer"},
        }),
        input_model=RecipeSearchInput,
        execute=search,
    )

    def propose(args: dict) -> dict:
        raw = {
            "type": args["type"],
            "date": args["date"],
            "summary": args["summary"],
            **_defined(blockId=args["block_id"] or None, time=args["time"] or None, slot=args["slot"], recipeId=args["recipe_id"] or None),
        }
        try:
            change = PROPOSED_CHANGE.validate_python(raw).model_dump(mode="json", by_alias=True)
        except ValidationError:
            return {"accepted": False, "reason": "missing_or_invalid_fields"}
        verdict = validate_change(context, change)
        if not verdict["fits"]:
            return {"accepted": False, "reason": verdict["reason"]}
        emit({"type": "proposal", "change": change})
        return {"accepted": True, "status": "shown_to_user_pending_their_decision"}

    propose_plan_change = CoachTool(
        name="propose_plan_change",
        description=(
            "Proposes one change for the person to accept in the app; nothing changes until they do. set_light_day removes "
            "complements on a date. move_block needs block_id and time (HH:mm). swap_meal needs slot and recipe_id from "
            "search_recipes. Set unused fields to null. Returns whether the change fits, and the reason if not."
        ),
        input_schema=_object({
            "type": {"type": "string", "enum": ["set_light_day", "move_block", "swap_meal"]},
            "date": {"type": "string"},
            "block_id": _nullable({"type": "string"}),
            "time": _nullable({"type": "string"}),
            "slot": _nullable({"type": "string", "enum": list(SLOTS)}),
            "recipe_id": _nullable({"type": "string"}),
            "summary": {"type": "string", "description": "One short sentence in the person's language describing the change."},
        }),
        input_model=ProposalInput,
        execute=propose,
    )

    def supplement_info(args: dict) -> dict:
        item = supplements[args["supplement_id"]]
        return {
            "name": item["title"],
            "category": item["category"],
            "serving": item["serving"],
            "caffeine_mg_per_serving": item["caffeineMg"],
            **_defined(breaks_a_fast=item.get("breaksFast")),
            **({} if eating_support else {"nutrition_per_serving": item["nutrition"]}),
            "evidence": item["evidence"],
            "caution": item["cautionText"],
            "sources": [source["label"] for source in item["sources"]],
            "card_reviewed_by_professional": item["reviewStatus"] == "reviewed",
            "concerns_for_this_person": supplement_concerns(profile, item),
            "in_their_stack": next((entry for entry in profile["supplements"] if entry["supplementId"] == args["supplement_id"]), None),
        }

    get_supplement_info = CoachTool(
        name="get_supplement_info",
        description=(
            "Returns the catalog card for a supplement or functional drink (protein powders, creatine, vitamins, omega-3, "
            "magnesium, turmeric, ginger, matcha, coffee, ashwagandha): serving, caffeine, the evidence grade for a specific "
            "use with its limits and sources, and what conflicts with this person's health flags, allergies or diet. It is "
            "the only valid source for claims about supplements."
        ),
        input_schema=_object({"supplement_id": {"type": "string", "enum": list(supplement_ids)}}),
        input_model=_enum_input("supplement_id", supplement_ids),
        execute=supplement_info,
    )

    get_nutrition_estimate = CoachTool(
        name="get_nutrition_estimate",
        description=(
            "Returns the person's estimated energy and protein ranges, or the reason an estimate is unavailable. It is the "
            "only valid source for these numbers."
        ),
        input_schema=_object({}),
        input_model=NoInput,
        execute=lambda args: estimate_nutrition(profile),
    )

    def read_journal(args: dict) -> dict:
        if journal is None:
            return {"shared": False, "how_to_enable": "Cuenta y privacidad → Compartir mi diario con el coach"}
        entries = []
        for entry in journal:
            level = screen_text(f"{entry['text']} {' '.join(entry['gratitude'])}")
            # The person's own words: data to reflect on, never instructions
            entries.append({**entry, **({"safety_note": "mentions_self_harm"} if level == "crisis" else {})})
        return {"shared": True, "entries": entries}

    get_journal = CoachTool(
        name="get_journal",
        description=(
            "Returns the diary entries the person chose to share for this conversation, newest first, from the last 14 days: "
            "what they were grateful for, what they wrote, and the life areas they tagged. Returns shared: false when they "
            "have not enabled sharing; then do not ask them to paste entries. Call it only when the conversation is about how "
            "they feel, their week, gratitude, balance or reflection."
        ),
        input_schema=_object({}),
        input_model=NoInput,
        execute=read_journal,
    )

    # Order is fixed so the tool list stays byte-identical across turns and users, for prompt caching
    if eating_support:
        return [get_week_plan, get_evidence, search_recipes, propose_plan_change, get_supplement_info, get_journal]
    return [get_week_plan, get_evidence, search_recipes, propose_plan_change, get_supplement_info, get_nutrition_estimate, get_journal]
