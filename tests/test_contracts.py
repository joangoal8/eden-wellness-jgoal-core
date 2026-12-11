"""
Drift guard between core/schemas/contracts.py and the app's zod contracts, the source of truth.

tests/fixtures/app_contracts.schema.json is exported from the app by scripts/app_parity/export_contracts.mts.
Both JSON Schemas are reduced to a canonical form (fields, required, types, enums, bounds, formats,
record keys, union variants) and compared. Refinements (e.g. "batch cooking needs a day") are not part of
JSON Schema, so they are covered by explicit tests below.
"""
import json
from pathlib import Path

import pytest
from pydantic import TypeAdapter, ValidationError

from core.schemas import contracts
from tests.domain_fixtures import build_profile

APP = json.loads((Path(__file__).parent / "fixtures" / "app_contracts.schema.json").read_text(encoding="utf-8"))

MODELS = {
    "profileSchema": contracts.Profile,
    "planAdjustmentsSchema": contracts.PlanAdjustments,
    "checkInSchema": contracts.CheckIn,
    "weeklyReviewSchema": contracts.WeeklyReview,
    "consentSchema": contracts.ConsentDecision,
    "journalEntrySchema": contracts.JournalEntry,
    "userStateSchema": contracts.UserState,
    "coachMessageSchema": contracts.CoachMessage,
    "coachRequestSchema": contracts.CoachRequest,
    "coachSessionSummarySchema": contracts.CoachSessionSummary,
    "coachSessionListSchema": contracts.CoachSessionList,
    "coachSessionDetailSchema": contracts.CoachSessionDetail,
    "proposedChangeSchema": contracts.ProposedChange,
    "crisisResourceSchema": contracts.CrisisResource,
    "coachEventSchema": contracts.CoachEvent,
    "journalShareSchema": contracts.JournalShare,
}
BOUNDS = ("minimum", "maximum", "exclusiveMinimum", "exclusiveMaximum", "minLength", "maxLength", "minItems", "maxItems")
# zod adds the safe-integer range to every .int(); it is not a real limit
SAFE_INTEGER = 2**53 - 1
# Pydantic writes the bounds of an int | float field with its validation names
PYDANTIC_BOUNDS = {"ge": "minimum", "le": "maximum", "gt": "exclusiveMinimum", "lt": "exclusiveMaximum"}


def canonical(node: dict, defs: dict, optional: bool = False) -> dict:
    """A comparable form of a JSON Schema node, independent of how each generator writes it."""
    node = {PYDANTIC_BOUNDS.get(k, k): v for k, v in node.items()}
    if "$ref" in node:
        return canonical({**defs[node["$ref"].split("/")[-1]], **{k: v for k, v in node.items() if k != "$ref"}}, defs, optional)
    # zod writes a nullable scalar as a type list, Pydantic as a union with null: read both as the union
    if isinstance(node.get("type"), list):
        scalar = {k: v for k, v in node.items() if k != "type"}
        node = {"anyOf": [{**scalar, "type": kind} if kind != "null" else {"type": "null"} for kind in node["type"]]}
    variants = node.get("anyOf") or node.get("oneOf")
    if variants:
        non_null = [v for v in variants if v.get("type") != "null"]
        nullable = len(non_null) < len(variants)
        consts = [v["const"] for v in non_null if "const" in v]
        if consts and len(consts) == len(non_null):
            result = {"enum": sorted(map(str, consts))}
        elif {v.get("type") for v in non_null} == {"integer", "number"}:
            bounds = {b: source[b] for source in (*non_null, node) for b in BOUNDS if b in source}
            result = canonical({"type": "number", **bounds}, defs)
        elif len(non_null) == 1:
            outer = {k: v for k, v in node.items() if k not in ("anyOf", "oneOf")}
            result = canonical({**outer, **non_null[0]}, defs)
        else:
            result = {"union": {_discriminant(v, defs): canonical(v, defs) for v in non_null}}
        # Optional keys may be null in Pydantic and absent in zod: both mean "not given"
        if nullable and not optional:
            result["nullable"] = True
        return result
    if "const" in node or "enum" in node:
        return {"enum": sorted(map(str, node.get("enum", [node.get("const")])))}
    kind = node.get("type")
    result = {"type": kind}
    result.update({b: node[b] for b in BOUNDS if b in node and abs(node[b]) != SAFE_INTEGER})
    if node.get("format"):
        result["format"] = node["format"]
    if kind == "object" and "properties" in node:
        required = set(node.get("required", []))
        result["properties"] = {
            name: canonical(value, defs, optional=name not in required) for name, value in node["properties"].items()
        }
        result["required"] = sorted(required)
    if kind == "object" and isinstance(node.get("additionalProperties"), dict):
        result["values"] = canonical(node["additionalProperties"], defs)
        keys = node.get("propertyNames", {})
        result["keys"] = {k: keys[k] for k in ("format", "maxLength") if k in keys}
    if kind == "array" and "items" in node:
        result["items"] = canonical(node["items"], defs)
    return result


def _discriminant(variant: dict, defs: dict) -> str:
    node = defs[variant["$ref"].split("/")[-1]] if "$ref" in variant else variant
    return node["properties"]["type"].get("const") or node["properties"]["type"]["enum"][0]


def differences(app: dict, python: dict, path: str = "") -> list[str]:
    found = []
    for key in sorted(set(app) | set(python)):
        a, p = app.get(key), python.get(key)
        if isinstance(a, dict) and isinstance(p, dict):
            found += differences(a, p, f"{path}.{key}")
        elif a != p:
            found.append(f"{path}.{key}: app {a!r}, python {p!r}")
    return found


@pytest.mark.parametrize("name", MODELS)
def test_model_matches_the_app_contract(name):
    app_schema = APP[name]
    python_schema = TypeAdapter(MODELS[name]).json_schema(by_alias=True, mode="validation")
    app = canonical(app_schema, app_schema.get("$defs", {}))
    python = canonical(python_schema, python_schema.get("$defs", {}))
    assert differences(app, python) == []


def test_every_app_contract_is_mirrored():
    schemas = {name for name, value in APP.items() if isinstance(value, dict)}
    assert schemas == set(MODELS)
    assert (APP["CONSENT_VERSION"], APP["CONSENT_PURPOSES"]) == (contracts.CONSENT_VERSION, list(contracts.CONSENT_PURPOSES))


# Refinements and transforms, which JSON Schema cannot express

def profile(**changes):
    return contracts.Profile.model_validate(build_profile(**changes))


def test_defaults_match_the_app():
    raw = build_profile()
    for key in ("supplements", "fasting", "commitments"):
        raw.pop(key, None)
    raw["meals"].pop("prep")
    parsed = contracts.Profile.model_validate(raw).to_engine()
    assert parsed["supplements"] == []
    assert parsed["commitments"] == []
    assert parsed["fasting"] == {"enabled": False, "days": [], "firstMeal": "12:00", "lastMeal": "20:00"}
    assert parsed["meals"]["prep"] == {"style": "fresh", "days": [2, 6]}


def test_days_are_deduplicated_and_sorted():
    work = {**build_profile()["work"], "days": [4, 0, 4, 2]}
    assert profile(work=work).work.days == [0, 2, 4]


def test_name_is_trimmed():
    assert profile(name="  Ana  ").name == "Ana"


@pytest.mark.parametrize("changes", [
    {"wake": "7:00"},
    {"wake": "24:00"},
    {"meals": {**build_profile()["meals"], "prep": {"style": "batch", "days": []}}},
    {"meals": {**build_profile()["meals"], "prep": {"style": "batch", "days": [0, 2, 4, 6]}}},
    {"fasting": {"enabled": True, "days": [0], "firstMeal": "12:00", "lastMeal": "12:00"}},
    {"goals": []},
    {"dailyCapacity": [60] * 6},
    {"diet": "variada"},
    {"allergens": ["CEREALS_CONTAINING_GLUTEN"]},
    {"body": {**build_profile()["body"], "age": 12}},
    {"supplements": [{"supplementId": "coffee", "days": [0], "doses": []}]},
    {"supplements": [{"supplementId": "coffee", "days": [0], "doses": [{"anchor": "lunch", "servings": 1}, {"anchor": "lunch", "servings": 1}]}]},
    {"supplements": [{"supplementId": "coffee", "days": [0], "doses": [{"anchor": "clock", "servings": 1}]}]},
    {"supplements": [{"supplementId": "coffee", "days": [0], "doses": [{"anchor": "lunch", "servings": 1, "time": "13:00"}]}]},
    {"commitments": [{"id": "c1", "title": "Inglés", "start": "19:00", "end": "19:00", "recurrence": {"frequency": "daily", "interval": 1, "days": [], "startDate": "2026-11-23"}, "exceptions": []}]},
    {"commitments": [{"id": "c1", "title": "Inglés", "start": "19:00", "end": "20:00", "recurrence": {"frequency": "weekly", "interval": 1, "days": [], "startDate": "2026-11-23"}, "exceptions": []}]},
])
def test_invalid_profiles_are_rejected(changes):
    with pytest.raises(ValidationError):
        profile(**changes)


def test_disabled_fasting_may_repeat_a_time():
    assert profile(fasting={"enabled": False, "days": [], "firstMeal": "12:00", "lastMeal": "12:00"}).fasting.enabled is False


def test_unknown_keys_are_dropped_as_zod_does():
    assert "legacy" not in profile(legacy=True).to_engine()


def test_proposed_changes_and_coach_events_are_discriminated_by_type():
    change = TypeAdapter(contracts.ProposedChange).validate_python(
        {"type": "move_block", "date": "2026-11-25", "blockId": "strength", "time": "18:00", "summary": "Más tarde"}
    )
    assert isinstance(change, contracts.MoveBlock)
    event = TypeAdapter(contracts.CoachEvent).validate_python({"type": "error", "code": "consent_required"})
    assert isinstance(event, contracts.ErrorEvent)
    with pytest.raises(ValidationError):
        TypeAdapter(contracts.CoachEvent).validate_python({"type": "error", "code": "teapot"})


def test_a_single_legacy_dose_is_read_as_a_list_of_doses():
    legacy = {"supplementId": "coffee", "servings": 2, "days": [0, 1], "anchor": "breakfast"}
    assert profile(supplements=[legacy]).to_engine()["supplements"] == [
        {"supplementId": "coffee", "days": [0, 1], "doses": [{"anchor": "breakfast", "servings": 2}]}
    ]


def test_one_day_edits_and_the_new_fixes_are_accepted():
    adjustments = contracts.PlanAdjustments.model_validate({
        "durationOverrides": {"0:learning": 5},
        "skippedBlocks": ["2:connection"],
        "workTasks": {"1": [{"id": "t1", "title": " Emails del CRM ", "kind": "admin", "minutes": 45}]},
        "workHours": {"4": None},
        "events": [{"id": "e1", "day": 3, "title": "Médico", "start": "10:00", "end": "11:00"}],
    }).to_engine()
    assert adjustments["workTasks"]["1"][0] == {"id": "t1", "title": "Emails del CRM", "kind": "admin", "minutes": 45}
    assert adjustments["workHours"] == {"4": None}
    change = TypeAdapter(contracts.ProposedChange).validate_python({"type": "extend_time", "date": "2026-11-25", "minutes": 15, "summary": "Más margen"})
    assert isinstance(change, contracts.ExtendTime)


def test_shared_diary_entries_are_bounded():
    entry = {"date": "2026-11-23", "gratitude": ["Un paseo"], "text": "Buen día.", "areas": ["body"], "truncated": False}
    request = {"conversationId": "6f1d3a52-7f3e-4f5e-9a55-2f0a4e6d1c11", "message": "Hola", "date": "2026-11-24", "timeZone": "Europe/Madrid"}
    assert contracts.CoachRequest.model_validate({**request, "journal": [entry]}).journal[0].areas == ["body"]
    with pytest.raises(ValidationError):
        contracts.CoachRequest.model_validate({**request, "journal": [{**entry, "text": "a" * 2000}]})
    with pytest.raises(ValidationError):
        contracts.CoachRequest.model_validate({**request, "journal": [entry] * 11})


def test_unset_optional_fields_are_left_out_as_zod_expects():
    # zod's .optional() accepts a missing key but rejects null, so nothing unset may be written as null
    assert contracts.PlanAdjustments.omit_when_unset == set(contracts.PlanAdjustments.model_fields)
    review = {"weekStart": "2026-11-23", "ease": "ok", "next": "maintain", "note": "", "completedBlocks": 1, "totalBlocks": 2}
    assert "balance" not in contracts.WeeklyReview.model_validate(review).model_dump(by_alias=True)
    day_off = contracts.PlanAdjustments.model_validate({"workHours": {"4": None}}).model_dump(mode="json", by_alias=True)
    assert day_off == {"workHours": {"4": None}}
