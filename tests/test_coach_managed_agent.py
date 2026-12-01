"""
The Eden Coach Managed Agent: its registry (core.coach.managed_agent.agent_registry) and the session handler
that runs coach turns on it, against a fake Managed Agents API. No test calls Anthropic.
"""
import asyncio
import json
from types import SimpleNamespace as Event
from uuid import UUID

import anthropic
import httpx2
import pytest

from core.coach.managed_agent import agent_registry
from core.coach.managed_agent.session_handler import (
    ENVIRONMENT_NAME,
    MAX_TOOL_CALLS,
    AgentSessionError,
    ManagedAgentCoachModel,
    delete_agent_sessions,
)
from core.coach.prompt import COACH_SYSTEM_PROMPT
from core.coach.psychology import build_psychology_tools
from core.coach.service import CoachDependencies, ConversationRef, run_coach_turn
from core.coach.store import DatabaseConversationStore
from core.coach.tools import ToolContext, build_coach_tools
from core.config import get_settings
from core.content import knowledge
from core.models.chat import Conversation
from core.llm import managed_agent
from core.llm.managed_agent import MAX_TOOL_DESCRIPTION_CHARS, AgentDefinition, prompt_headroom
from tests.test_app_api import register
from tests.test_coach import REQUEST, FakeClassifier, state

CONVERSATION = REQUEST["conversationId"]


def api_error(kind: type[anthropic.APIStatusError], status: int) -> anthropic.APIStatusError:
    return kind("refused", response=httpx2.Response(status, request=httpx2.Request("POST", "https://api.anthropic.com")), body=None)


# -- Events as the stream delivers them ---------------------------------------------------------------------

def preview(event_id, *deltas):
    return [
        Event(type="event_start", event=Event(type="agent.message", id=event_id)),
        *(Event(type="event_delta", event_id=event_id, delta=Event(type="content_delta", index=0, content=Event(type="text", text=d))) for d in deltas),
    ]


def message(event_id, text):
    return Event(type="agent.message", id=event_id, content=[Event(type="text", text=text)])


def tool_use(event_id, name, tool_input):
    return Event(type="agent.custom_tool_use", id=event_id, name=name, input=tool_input)


def idle(reason="end_turn"):
    return Event(type="session.status_idle", stop_reason=Event(type=reason))


class FakeStream:
    def __init__(self, events):
        self.events, self.closed = events, False

    def __aiter__(self):
        return self._iterate()

    async def _iterate(self):
        for event in self.events:
            if event == "block":
                await asyncio.sleep(3600)
            yield event

    async def close(self):
        self.closed = True


class FakeApi:
    """The slice of client.beta the handler uses. `turns` are the event lists of the streams it will open."""

    def __init__(self, *turns, send_error=None):
        self.turns, self.send_error = list(turns), send_error
        self.sent, self.created, self.deleted, self.streams = [], [], [], []
        self.environments = []
        self.beta = Event(
            sessions=Event(create=self.create, delete=self.delete, events=Event(stream=self.stream, send=self.send)),
            environments=Event(list=self.list_environments, create=self.create_environment),
        )

    async def list_environments(self, limit):
        async def page():
            for environment in self.environments:
                yield environment
        return page()

    async def create_environment(self, name, config):
        environment = Event(id=f"env_{len(self.environments) + 1}", name=name, config=config)
        self.environments.append(environment)
        return environment

    async def create(self, agent, environment_id, metadata):
        self.created.append({"agent": agent, "environment_id": environment_id, "metadata": metadata})
        return Event(id=f"sesn_{len(self.created)}")

    async def delete(self, session_id):
        if session_id == "sesn_gone":
            raise api_error(anthropic.NotFoundError, 404)
        if session_id == "sesn_down":
            raise api_error(anthropic.InternalServerError, 500)
        self.deleted.append(session_id)

    async def stream(self, session_id, event_deltas, timeout):
        assert event_deltas == ["agent.message"]
        stream = FakeStream(self.turns.pop(0))
        self.streams.append(stream)
        return stream

    async def send(self, session_id, events):
        if self.send_error and events[0]["type"] == "user.message":
            error, self.send_error = self.send_error, None
            raise error
        self.sent.append((session_id, events[0]))


class MemoryStore:
    def __init__(self, linked=None):
        self.links = dict(linked or {})

    async def agent_session(self, user_id, conversation_id):
        return self.links.get((user_id, conversation_id))

    async def link_agent_session(self, user_id, conversation_id, agent_session_id):
        self.links[(user_id, conversation_id)] = agent_session_id


def coach_tools(eating_support=False):
    context = ToolContext(state=state(), today="2026-11-24", eating_support=eating_support, journal=None, emit=lambda event: None)
    return [*build_coach_tools(context), *build_psychology_tools()]


async def run(api, store, *, history=(), tools=None, text=None):
    shown = [] if text is None else text
    reply = await ManagedAgentCoachModel("agent_1", api).run(
        system="ignored",
        history=list(history),
        context="<user_context>{}</user_context>",
        message="¿Qué hago hoy?",
        tools=coach_tools() if tools is None else tools,
        on_text=shown.append,
        conversation=ConversationRef("user-1", CONVERSATION, store),
    )
    return reply, shown


def user_texts(sent_event) -> list[str]:
    return [block["text"] for block in sent_event["content"]]


# -- Registry -----------------------------------------------------------------------------------------------

def test_the_definition_deploys():
    definition = agent_registry.definition()
    assert isinstance(definition, AgentDefinition)
    assert definition.name == "Eden Coach" and definition.env_var == "EDEN_COACH_AGENT_ID"
    assert definition.model == {"id": get_settings().coach_model, "effort": "medium"}
    assert prompt_headroom(definition.instructions) > 50_000
    assert definition.skills == []


def test_the_prompt_composes_the_coach_the_psychology_policy_and_how_it_applies_in_eden():
    prompt = agent_registry.instructions()
    assert prompt.startswith(COACH_SYSTEM_PROMPT)
    assert knowledge.support_prompt() in prompt
    assert prompt.rstrip().endswith("</psychology_in_eden>")


def test_declares_exactly_the_tools_the_handler_dispatches():
    """A tool declared but not dispatched hangs the turn that calls it; one dispatched but not declared is dead."""
    declared = agent_registry.definition().custom_tool_names
    assert declared == {tool.name for tool in coach_tools()}
    assert {"list_psychology_domains", "get_psychology_domain", "get_nutrition_estimate"} <= declared


def test_tool_descriptions_fit_and_schemas_are_objects():
    for tool in agent_registry.definition().tools:
        assert tool["type"] == "custom"
        assert len(tool["description"]) <= MAX_TOOL_DESCRIPTION_CHARS
        assert tool["input_schema"]["type"] == "object"


def test_refuses_a_definition_that_cannot_deploy():
    tool = {"type": "custom", "name": "a", "description": "", "input_schema": {"type": "object"}}
    with pytest.raises(ValueError, match="duplicate"):
        AgentDefinition(name="x", model={"id": "m"}, instructions="p", tools=[tool, tool])
    with pytest.raises(ValueError, match="characters"):
        AgentDefinition(name="x", model={"id": "m"}, instructions="p" * 100_000, tools=[tool])


# -- Session handler ----------------------------------------------------------------------------------------

@pytest.mark.asyncio
async def test_opens_and_links_a_session_on_the_first_turn():
    api, store = FakeApi([*preview("m1", "Hola"), message("m1", "Hola"), idle()]), MemoryStore()
    reply, shown = await run(api, store)
    assert reply == "Hola" and shown == ["Hola"]
    assert api.created == [{"agent": "agent_1", "environment_id": "env_1", "metadata": {"conversation_id": CONVERSATION}}]
    assert api.environments[0].name == ENVIRONMENT_NAME
    assert store.links == {("user-1", CONVERSATION): "sesn_1"}
    session_id, sent = api.sent[0]
    assert session_id == "sesn_1" and user_texts(sent) == ["<user_context>{}</user_context>", "¿Qué hago hoy?"]
    assert api.streams[0].closed


@pytest.mark.asyncio
async def test_reuses_the_linked_session_and_its_history():
    api = FakeApi([message("m1", "Hola"), idle()])
    reply, _ = await run(api, MemoryStore({("user-1", CONVERSATION): "sesn_9"}), history=[{"role": "user", "text": "antes"}])
    assert reply == "Hola" and api.created == []
    assert api.sent[0][0] == "sesn_9" and len(user_texts(api.sent[0][1])) == 2


@pytest.mark.asyncio
async def test_carries_the_stored_history_into_a_new_session():
    api = FakeApi([message("m1", "Hola"), idle()])
    await run(api, MemoryStore(), history=[{"role": "user", "text": "Duermo mal"}, {"role": "assistant", "text": "Vaya"}])
    earlier = user_texts(api.sent[0][1])[0]
    assert earlier == "<earlier_conversation>\nuser: Duermo mal\nassistant: Vaya\n</earlier_conversation>"


@pytest.mark.asyncio
async def test_completes_previews_the_server_shed():
    api = FakeApi([*preview("m1", "Ho"), message("m1", "Hola, ¿qué tal?"), idle()])
    reply, shown = await run(api, MemoryStore())
    assert shown == ["Ho", "la, ¿qué tal?"] and reply == "Hola, ¿qué tal?"


@pytest.mark.asyncio
async def test_runs_custom_tools_here_and_waits_while_the_agent_needs_them():
    api = FakeApi([
        *preview("m1", "Miro tu semana."), message("m1", "Miro tu semana."),
        tool_use("t1", "get_psychology_domain", {"domain_id": "K25"}), idle("requires_action"),
        message("m2", " Tienes hueco el jueves."), idle(),
    ])
    reply, shown = await run(api, MemoryStore())
    assert reply == "Miro tu semana. Tienes hueco el jueves."
    assert shown == ["Miro tu semana.", " Tienes hueco el jueves."]
    _, result = api.sent[1]
    assert result["type"] == "user.custom_tool_result" and result["custom_tool_use_id"] == "t1"
    assert not result["is_error"] and json.loads(result["content"][0]["text"])["id"] == "K25"


@pytest.mark.asyncio
async def test_answers_a_tool_withheld_for_this_person_with_an_error():
    api = FakeApi([tool_use("t1", "get_nutrition_estimate", {}), idle("requires_action"), message("m1", "Vale."), idle()])
    await run(api, MemoryStore(), tools=coach_tools(eating_support=True))
    _, result = api.sent[1]
    assert result["is_error"] and "not available" in result["content"][0]["text"]


@pytest.mark.asyncio
async def test_answers_invalid_tool_input_with_an_error_instead_of_failing_the_turn():
    api = FakeApi([tool_use("t1", "get_week_plan", {"date": "mañana"}), idle("requires_action"), message("m1", "Vale."), idle()])
    reply, _ = await run(api, MemoryStore())
    assert reply == "Vale." and api.sent[1][1]["is_error"]


@pytest.mark.asyncio
async def test_caps_tool_calls_per_turn():
    calls = [event for n in range(MAX_TOOL_CALLS + 1) for event in (tool_use(f"t{n}", "list_psychology_domains", {}), idle("requires_action"))]
    api = FakeApi([*calls, message("m1", "Listo."), idle()])
    await run(api, MemoryStore())
    results = [event for _, event in api.sent if event["type"] == "user.custom_tool_result"]
    assert [result["is_error"] for result in results] == [False] * MAX_TOOL_CALLS + [True]


@pytest.mark.asyncio
async def test_replaces_a_session_that_no_longer_takes_messages():
    api = FakeApi([], [message("m1", "Hola"), idle()], send_error=api_error(anthropic.BadRequestError, 400))
    store = MemoryStore({("user-1", CONVERSATION): "sesn_stuck"})
    reply, _ = await run(api, store, history=[{"role": "user", "text": "antes"}])
    assert reply == "Hola"
    assert store.links[("user-1", CONVERSATION)] == "sesn_1"
    assert user_texts(api.sent[0][1])[0].startswith("<earlier_conversation>")


@pytest.mark.parametrize("ending", [Event(type="session.status_terminated"), Event(type="session.error", error="overloaded"), idle("retries_exhausted")])
@pytest.mark.asyncio
async def test_fails_a_turn_the_agent_did_not_finish(ending):
    with pytest.raises(AgentSessionError):
        await run(FakeApi([message("m1", "Ho"), ending]), MemoryStore())


@pytest.mark.asyncio
async def test_fails_when_the_stream_ends_mid_turn():
    with pytest.raises(AgentSessionError, match="mid-turn"):
        await run(FakeApi([message("m1", "Ho")]), MemoryStore())


@pytest.mark.asyncio
async def test_interrupts_the_agent_when_the_client_goes_away():
    api = FakeApi([message("m1", "Ho"), "block"])
    task = asyncio.ensure_future(run(api, MemoryStore()))
    await asyncio.sleep(0.01)
    task.cancel()
    with pytest.raises(asyncio.CancelledError):
        await task
    assert api.sent[-1] == ("sesn_1", {"type": "user.interrupt"})
    assert api.streams[0].closed


@pytest.mark.asyncio
async def test_streams_a_whole_coach_turn_through_the_service():
    """The router's wiring: the psychology tools come with the engine and are announced like the coach's own."""
    api = FakeApi([
        tool_use("t1", "list_psychology_domains", {}), idle("requires_action"),
        *preview("m1", "Hola"), message("m1", "Hola"), idle(),
    ])
    stored = []

    class Conversations(MemoryStore):
        async def recent(self, user_id, conversation_id, limit):
            return []

        async def append(self, user_id, conversation_id, turns):
            stored.extend(turns)

    deps = CoachDependencies(
        model=ManagedAgentCoachModel("agent_1", api), classifier=FakeClassifier(), conversations=Conversations(),
        extra_tools=tuple(build_psychology_tools()),
    )
    events = [event async for event in run_coach_turn(deps, "user-1", state(), REQUEST)]
    assert events == [{"type": "tool", "name": "list_psychology_domains"}, {"type": "text", "delta": "Hola"}, {"type": "done"}]
    assert stored == [{"role": "user", "text": REQUEST["message"]}, {"role": "assistant", "text": "Hola"}]



def test_names_the_workspace_when_the_key_is_not_scoped_to_one(monkeypatch):
    monkeypatch.setattr(get_settings(), "anthropic_api_key", "sk-ant-test")
    monkeypatch.setattr(get_settings(), "anthropic_workspace_id", "wrkspc_eden")
    assert managed_agent.client().default_headers["anthropic-workspace-id"] == "wrkspc_eden"
    monkeypatch.setattr(get_settings(), "anthropic_workspace_id", "")
    assert "anthropic-workspace-id" not in managed_agent.client().default_headers

@pytest.mark.asyncio
async def test_deletes_sessions_and_skips_those_already_gone(monkeypatch):
    api = FakeApi()
    monkeypatch.setattr("core.coach.managed_agent.session_handler.managed_agent.client", lambda: api)
    await delete_agent_sessions(["sesn_1", "sesn_gone", "sesn_2"])
    assert api.deleted == ["sesn_1", "sesn_2"]
    with pytest.raises(anthropic.InternalServerError):
        await delete_agent_sessions(["sesn_down"])


# -- Account deletion ---------------------------------------------------------------------------------------

@pytest.fixture
def remote(monkeypatch):
    api = FakeApi()
    monkeypatch.setattr("core.coach.managed_agent.session_handler.managed_agent.client", lambda: api)
    monkeypatch.setattr("core.routers.me.delete_firebase_user", lambda uid: None)
    monkeypatch.setattr("core.routers.account.delete_firebase_user", lambda uid: None)
    return api


async def link(session_maker, agent_session_id):
    async with session_maker() as session:
        await DatabaseConversationStore(session).link_agent_session("user-1", CONVERSATION, agent_session_id)


async def conversations(session_maker) -> list:
    async with session_maker() as session:
        return [await session.get(Conversation, UUID(CONVERSATION))]


@pytest.mark.parametrize("path", ["/v1/me", "/api/account"])
@pytest.mark.asyncio
async def test_deleting_the_account_deletes_the_coachs_sessions(client, session_maker, remote, path):
    await register(client)
    await link(session_maker, "sesn_1")
    assert (await client.delete(path)).status_code == 204
    assert remote.deleted == ["sesn_1"]
    assert await conversations(session_maker) == [None]


@pytest.mark.parametrize("path", ["/v1/me", "/api/account"])
@pytest.mark.asyncio
async def test_deletes_nothing_when_a_session_cannot_be_deleted(client, session_maker, remote, path):
    """The conversation rows are the only record of the remote sessions, so they stay until a retry succeeds."""
    await register(client)
    await link(session_maker, "sesn_down")
    response = await client.delete(path)
    assert response.status_code == 502
    if path == "/v1/me":
        assert response.json() == {"error": "coach_history_not_deleted"}
    assert (await conversations(session_maker))[0].agent_session_id == "sesn_down"
