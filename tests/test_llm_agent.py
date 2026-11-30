"""
The coach's agent loop and classifier on a scripted ChatModel: they work on any provider that implements
core.llm.port, and the Anthropic adapter translates the provider-neutral turns to its API.
"""
import json

import pytest

from core.coach.agent import AgentCoachModel, ModelDeclinedError, ModelSafetyClassifier, SafetyVerdict
from core.llm.anthropic import to_anthropic_message
from core.llm.port import MalformedToolCallError, Message, ModelTurn, ModelUnavailableError, ToolCall, ToolResult
from tests.test_coach import state, tools_for



class ScriptedModel:
    """Answers each call with the next scripted turn, or raises it when it is an exception."""

    def __init__(self, *script):
        self.script = list(script)
        self.calls: list[dict] = []

    async def respond(self, *, system, messages, tools, effort, max_tokens, on_text):
        self.calls.append({"messages": list(messages), "tools": tools, "effort": effort})
        step = self.script.pop(0)
        if isinstance(step, Exception):
            raise step
        on_text(step.text)
        return step

    async def structured(self, *, system, message, schema, effort):
        self.calls.append({"message": message, "schema": schema, "effort": effort})
        step = self.script.pop(0)
        if isinstance(step, Exception):
            raise step
        return step


async def run(model, history=()):
    tools, _ = tools_for(state())
    streamed: list[str] = []
    reply = await AgentCoachModel(model).run(
        system="system", history=list(history), context="context", message="hola", tools=list(tools.values()), on_text=streamed.append,
    )
    return reply, streamed


@pytest.mark.asyncio
async def test_runs_the_tools_the_model_calls_and_answers_with_their_results():
    model = ScriptedModel(
        ModelTurn(text="Miro tu semana. ", stop="tool_calls", tool_calls=(ToolCall("call-1", "get_week_plan", {"date": "2026-11-24"}),), native=["opaque"]),
        ModelTurn(text="Tienes fuerza el miércoles.", stop="end"),
    )
    reply, streamed = await run(model, history=[{"role": "user", "text": "antes"}, {"role": "assistant", "text": "vale"}])

    assert reply == "Miro tu semana. Tienes fuerza el miércoles."
    assert streamed == ["Miro tu semana. ", "Tienes fuerza el miércoles."]
    first, second = model.calls
    assert [m.texts for m in first["messages"]] == [("antes",), ("vale",), ("context", "hola")]
    assert first["effort"] == "medium"
    assert [tool.name for tool in first["tools"]][0] == "get_week_plan"
    assistant, results = second["messages"][-2:]
    assert assistant.native == ["opaque"] and assistant.tool_calls[0].id == "call-1"
    (result,) = results.tool_results
    assert result.call_id == "call-1" and not result.is_error
    assert json.loads(result.content)["week_start"] == "2026-11-23"


@pytest.mark.asyncio
async def test_an_unknown_tool_is_reported_to_the_model_not_raised():
    model = ScriptedModel(
        ModelTurn(text="", stop="tool_calls", tool_calls=(ToolCall("call-1", "delete_everything", {}),)),
        ModelTurn(text="No puedo hacer eso.", stop="end"),
    )
    reply, _ = await run(model)
    assert reply == "No puedo hacer eso."
    (result,) = model.calls[1]["messages"][-1].tool_results
    assert result.is_error and "Unknown tool" in result.content


@pytest.mark.asyncio
async def test_a_refusal_is_raised_so_the_turn_is_not_stored():
    with pytest.raises(ModelDeclinedError, match="cyber"):
        await run(ScriptedModel(ModelTurn(text="", stop="refusal", refusal_category="cyber")))


@pytest.mark.asyncio
async def test_unparseable_tool_input_is_asked_again_a_bounded_number_of_times():
    reply, _ = await run(ScriptedModel(MalformedToolCallError("bad json"), ModelTurn(text="Listo.", stop="end")))
    assert reply == "Listo."
    with pytest.raises(MalformedToolCallError):
        await run(ScriptedModel(*[MalformedToolCallError("bad json")] * 3))


@pytest.mark.asyncio
async def test_provider_failures_are_not_retried():
    model = ScriptedModel(ModelUnavailableError("overloaded"), ModelTurn(text="never", stop="end"))
    with pytest.raises(ModelUnavailableError):
        await run(model)
    assert len(model.calls) == 1


@pytest.mark.asyncio
async def test_classifier_returns_the_verdict_and_fails_on_none():
    model = ScriptedModel(SafetyVerdict(level="eating_risk"), None)
    classifier = ModelSafetyClassifier(model)
    assert await classifier.classify("no he comido en tres días") == "eating_risk"
    assert model.calls[0]["schema"] is SafetyVerdict and model.calls[0]["effort"] == "low"
    with pytest.raises(RuntimeError):
        await classifier.classify("hola")


def test_anthropic_replays_its_own_assistant_turns_and_sends_tool_results():
    assert to_anthropic_message(Message(role="user", texts=("hola",))) == {"role": "user", "content": "hola"}
    assert to_anthropic_message(Message(role="user", texts=("ctx", "hola"))) == {
        "role": "user", "content": [{"type": "text", "text": "ctx"}, {"type": "text", "text": "hola"}],
    }
    native = [{"type": "text", "text": "Miro"}, {"type": "tool_use", "id": "t1", "name": "get_week_plan", "input": {}}]
    assert to_anthropic_message(Message(role="assistant", texts=("Miro",), native=native)) == {"role": "assistant", "content": native}
    assert to_anthropic_message(Message(role="assistant", texts=("vale",))) == {"role": "assistant", "content": "vale"}
    assert to_anthropic_message(Message(role="user", tool_results=(ToolResult("t1", "{}", False),))) == {
        "role": "user", "content": [{"type": "tool_result", "tool_use_id": "t1", "content": "{}", "is_error": False}],
    }
