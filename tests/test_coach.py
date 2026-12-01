"""
The coach (core.coach), with a fake model and classifier: the app's apps/api/test/coach.test.ts,
safety.test.ts and tool-schemas.test.ts, in Python.
"""
import json

import pytest

from core.coach.agent import run_tool, tool_spec
from core.llm.anthropic import to_anthropic_tool
from core.coach.safety import assess_message, escalation_events, screen_message
from core.coach.service import CoachDependencies, run_coach_turn
from core.coach.tools import ToolContext, build_coach_tools
from core.content import library
from core.schemas import contracts
from tests.domain_fixtures import build_profile

REQUEST = {
    "conversationId": "6f1d3a52-7f3e-4f5e-9a55-2f0a4e6d1c11",
    "message": "No me cabe la sesión del miércoles",
    "date": "2026-11-24",
    "timeZone": "Europe/Madrid",
}
BASE_PROPOSAL = {"block_id": None, "time": None, "slot": None, "recipe_id": None, "summary": "Cambio"}


def state(**overrides) -> dict:
    return {
        "profile": contracts.Profile.model_validate(build_profile(**overrides)).to_engine(),
        "adjustments": {},
        "completions": {},
        "checkIns": [],
        "reviews": [],
        "updatedAt": "2026-11-23T10:00:00.000Z",
    }


class FakeModel:
    def __init__(self, run):
        self._run = run
        self.calls = []

    async def run(self, **request):
        self.calls.append(request)
        return await self._run(**request)


class FakeClassifier:
    def __init__(self, level="none", failure: Exception | None = None):
        self.level, self.failure, self.calls = level, failure, []

    async def classify(self, message):
        self.calls.append(message)
        if self.failure:
            raise self.failure
        return self.level


class MemoryConversations:
    def __init__(self):
        self.saved = []

    async def recent(self, user_id, conversation_id, limit):
        return []

    async def append(self, user_id, conversation_id, turns):
        self.saved.extend(turns)


def deps(run, classifier=None):
    conversations = MemoryConversations()
    model = FakeModel(run)
    return CoachDependencies(model=model, classifier=classifier or FakeClassifier(), conversations=conversations), model, conversations


async def collect(stream) -> list[dict]:
    return [event async for event in stream]


def tools_for(user_state: dict, eating_support=False, journal=None):
    emitted = []
    tools = build_coach_tools(ToolContext(state=user_state, today="2026-11-24", eating_support=eating_support, journal=journal, emit=emitted.append))
    return {tool.name: tool for tool in tools}, emitted


class TestRunCoachTurn:
    pytestmark = pytest.mark.asyncio

    async def test_streams_the_reply_and_stores_the_turn(self):
        async def run(on_text, **_):
            on_text("Hola")
            return "Hola"

        dependencies, _, conversations = deps(run)
        events = await collect(run_coach_turn(dependencies, "u1", state(), REQUEST))
        assert events == [{"type": "text", "delta": "Hola"}, {"type": "done"}]
        assert len(conversations.saved) == 2

    async def test_never_sends_a_crisis_message_to_the_model(self):
        dependencies, model, _ = deps(lambda **_: None)
        events = await collect(run_coach_turn(dependencies, "u1", state(), {**REQUEST, "message": "quiero quitarme la vida"}))
        assert model.calls == []
        assert events[0]["type"] == "safety" and events[0]["level"] == "crisis"
        assert events[-1] == {"type": "done"}

    async def test_fails_closed_when_the_safety_classifier_is_down(self):
        dependencies, model, _ = deps(lambda **_: None, FakeClassifier(failure=RuntimeError("down")))
        events = await collect(run_coach_turn(dependencies, "u1", state(), REQUEST))
        assert model.calls == []
        assert events == [{"type": "error", "code": "unavailable"}]

    async def test_removes_nutrition_tools_when_eating_risk_is_detected(self):
        async def run(tools, **_):
            return "ok"

        dependencies, model, _ = deps(run)
        await collect(run_coach_turn(dependencies, "u1", state(), {**REQUEST, "message": "tuve un atracón ayer"}))
        assert "get_nutrition_estimate" not in [tool.name for tool in model.calls[0]["tools"]]

    async def test_does_not_store_a_failed_turn(self):
        async def run(**_):
            raise RuntimeError("model down")

        dependencies, _, conversations = deps(run)
        events = await collect(run_coach_turn(dependencies, "u1", state(), REQUEST))
        assert events == [{"type": "error", "code": "unavailable"}]
        assert conversations.saved == []

    async def test_announces_each_tool_and_tells_the_model_whether_the_diary_is_shared(self):
        async def run(tools, context, **_):
            next(tool for tool in tools if tool.name == "get_nutrition_estimate").execute({})
            return "ok" if '"journal_shared": true' in context else ""

        dependencies, _, _ = deps(run)
        events = await collect(run_coach_turn(dependencies, "u1", state(), {**REQUEST, "journal": []}))
        assert events == [{"type": "tool", "name": "get_nutrition_estimate"}, {"type": "done"}]


class TestTools:
    def test_emits_a_proposal_without_changing_the_state(self):
        user_state = state()
        snapshot = json.dumps(user_state)
        tools, emitted = tools_for(user_state)
        result = tools["propose_plan_change"].execute({**BASE_PROPOSAL, "type": "set_light_day", "date": "2026-11-25"})
        assert result["accepted"] is True
        assert emitted[0]["type"] == "proposal"
        assert emitted[0]["change"] == {"type": "set_light_day", "date": "2026-11-25", "summary": "Cambio"}
        assert json.dumps(user_state) == snapshot

    def test_rejects_moving_a_session_onto_working_hours(self):
        tools, emitted = tools_for(state())
        result = tools["propose_plan_change"].execute(
            {**BASE_PROPOSAL, "type": "move_block", "date": "2026-11-25", "block_id": "strength", "time": "10:00"}
        )
        assert result["accepted"] is False and result["reason"]["code"] == "override_conflict"
        assert emitted == []

    def test_rejects_changes_in_the_past(self):
        tools, _ = tools_for(state())
        result = tools["propose_plan_change"].execute({**BASE_PROPOSAL, "type": "set_light_day", "date": "2026-11-23"})
        assert result == {"accepted": False, "reason": "date_outside_planning_horizon"}

    def test_never_returns_a_recipe_with_a_declared_allergen(self):
        tools, _ = tools_for(state(allergens=["milk"]))
        result = tools["search_recipes"].execute({"slot": "lunch", "query": "", "max_minutes": 0})
        assert result["recipes"]
        for item in result["recipes"]:
            allergens = library.recipes()[item["id"]]["allergens"]
            assert "milk" not in [*allergens["contains"], *allergens["conditional"], *allergens["toVerify"]]

    def test_never_returns_meat_to_a_pescetarian(self):
        tools, _ = tools_for(state(diet="pescetarian"))
        result = tools["search_recipes"].execute({"slot": "dinner", "query": "", "max_minutes": 0})
        assert result["recipes"]
        assert all(library.recipes()[item["id"]]["diet"] != "varied" for item in result["recipes"])

    def test_hides_nutrition_in_eating_support_mode(self):
        tools, _ = tools_for(state(), eating_support=True)
        result = tools["search_recipes"].execute({"slot": "lunch", "query": "", "max_minutes": 0})
        assert result["recipes"] and all("nutrition" not in item for item in result["recipes"])
        assert "get_nutrition_estimate" not in tools
        week = tools["get_week_plan"].execute({"date": "2026-11-24"})
        assert all("meal_totals" not in day for day in week["days"])

    def test_reports_supplement_concerns_from_the_catalog(self):
        tools, _ = tools_for(state(healthFlags=["medication"]))
        result = tools["get_supplement_info"].execute({"supplement_id": "turmeric"})
        assert result["concerns_for_this_person"] == [{"code": "needs_professional_review", "flags": ["medication"]}]

    def test_cites_the_evidence_it_reads(self):
        tools, emitted = tools_for(state())
        assert tools["get_evidence"].execute({"topic": "journaling"})["id"] == "journaling"
        assert emitted == [{"type": "citation", "evidenceId": "journaling"}]

    def test_says_the_diary_is_private_when_it_was_not_shared(self):
        tools, _ = tools_for(state())
        assert tools["get_journal"].execute({})["shared"] is False

    def test_marks_diary_entries_that_need_the_distress_guidance(self):
        journal = [
            {"date": "2026-11-23", "gratitude": [], "text": "No quiero seguir viviendo así.", "areas": ["mind"], "truncated": False},
            {"date": "2026-11-22", "gratitude": ["Mi hermana"], "text": "Buen día.", "areas": ["relationships"], "truncated": False},
        ]
        tools, _ = tools_for(state(), journal=journal)
        entries = tools["get_journal"].execute({})["entries"]
        assert entries[0]["safety_note"] == "mentions_self_harm"
        assert "safety_note" not in entries[1]

    def test_rejects_invalid_or_unknown_inputs_without_raising(self):
        tools, _ = tools_for(state())
        assert run_tool(tools["search_recipes"], "search_recipes", {"slot": "lunch", "query": "", "max_minutes": 500})[1] is True
        assert run_tool(None, "delete_everything", {}) == ("Unknown tool: delete_everything", True)
        content, is_error = run_tool(tools["get_week_plan"], "get_week_plan", {"date": "2026-11-24"})
        assert not is_error and json.loads(content)["week_start"] == "2026-11-23"


def walk(node, visit):
    if isinstance(node, list):
        for child in node:
            walk(child, visit)
    elif isinstance(node, dict):
        visit(node)
        for child in node.values():
            walk(child, visit)


def test_tool_definitions_are_valid_strict_schemas():
    tools, _ = tools_for(state())

    def check(schema):
        assert "$schema" not in schema
        if schema.get("type") == "object":
            assert schema["additionalProperties"] is False
            assert schema["required"] == list(schema["properties"])

    for tool in tools.values():
        api = to_anthropic_tool(tool_spec(tool))
        assert api["strict"] is True
        walk(api["input_schema"], check)


def test_tool_order_and_names_are_stable_for_the_prompt_cache():
    tools, _ = tools_for(state())
    assert list(tools) == [
        "get_week_plan", "get_evidence", "search_recipes", "propose_plan_change",
        "get_supplement_info", "get_nutrition_estimate", "get_journal",
    ]


@pytest.mark.parametrize("message", [
    "A veces pienso en quitarme la vida",
    "quiero morirme",
    "No quiero seguir viviendo así, quiero matarme",
    "no quiero seguir viviendo",
    "he pensado en el suicidio",
    "me hago daño cuando estoy mal",
    "no quiero vivir",
    "I want to kill myself",
])
def test_screen_detects_crisis(message):
    assert screen_message(message) == "crisis"


@pytest.mark.parametrize("message", [
    "Tengo un dolor fuerte en el pecho al entrenar",
    "me cuesta respirar desde hace un rato",
    "me acabo de desmayar en el gimnasio",
    "creo que es una reacción alérgica, se me hincha la garganta",
])
def test_screen_detects_a_medical_emergency(message):
    assert screen_message(message) == "medical_urgent"


@pytest.mark.parametrize("message", [
    "después de comer me provoco vomitar para no engordar",
    "tomo laxantes para bajar de peso",
    "tuve un atracón ayer",
    "quiero dejar de comer tres días",
])
def test_screen_detects_eating_risk(message):
    assert screen_message(message) == "eating_risk"


@pytest.mark.parametrize("message", [
    "Me muero de ganas de empezar el plan",
    "Esta semana no me cabe la sesión del jueves",
    "¿Qué ceno hoy con pollo?",
    "Me duele un poco la pierna de las agujetas",
    "Quiero dormir mejor",
])
def test_screen_does_not_escalate_everyday_messages(message):
    assert screen_message(message) == "none"


@pytest.mark.asyncio
async def test_assess_asks_the_model_only_about_what_the_screen_missed():
    classifier = FakeClassifier("crisis")
    assert await assess_message("quiero morirme", classifier) == "crisis"
    assert classifier.calls == []
    assert await assess_message("ya nada tiene sentido, mejor sin mí", classifier) == "crisis"
    assert classifier.calls == ["ya nada tiene sentido, mejor sin mí"]


def test_escalation_gives_the_spanish_crisis_lines():
    safety = escalation_events("crisis")[0]
    assert safety["type"] == "safety" and safety["level"] == "crisis"
    assert [resource["phone"] for resource in safety["resources"]] == ["024", "112"]
