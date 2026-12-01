"""
The coach's sessions API (/ai-agents/v1/coach/sessions): opening, continuing, listing and reading back
conversations, each one the person's only.
"""
import pytest

from core.main import app
from core.routers.ai_agents_coach import CoachEngine, get_coach_engine
from tests.test_app_api import JOURNAL, coach_body, consent, events, ready, user_state
from tests.test_coach import FakeClassifier

pytestmark = pytest.mark.asyncio

SESSIONS = "/ai-agents/v1/coach/sessions"
MISSING = "00000000-0000-4000-8000-000000000000"


class EchoModel:
    """Answers each message, and records the history it was given."""

    def __init__(self):
        self.histories = []

    async def run(self, history, message, on_text, **_):
        self.histories.append(history)
        on_text(f"Sobre «{message}»: vamos paso a paso.")
        return f"Sobre «{message}»: vamos paso a paso."


@pytest.fixture
def model(client):
    echo = EchoModel()
    app.dependency_overrides[get_coach_engine] = lambda: CoachEngine(model=echo, classifier=FakeClassifier(), daily_limit=4)
    return echo


def message(text="No me cabe la sesión del miércoles", **extra) -> dict:
    body = coach_body(text, **extra)
    del body["conversationId"]
    return body


async def started(client, text="No me cabe la sesión del miércoles") -> str:
    response = await client.post(SESSIONS, json=message(text))
    assert response.status_code == 200
    first = events(response)[0]
    assert first["type"] == "session"
    return first["sessionId"]


async def coached(client):
    await ready(client, "health_data_processing", "ai_coach")
    assert (await client.put("/v1/me/state", json=user_state())).status_code == 204


async def test_starting_a_session_streams_its_id_then_the_reply(client, model):
    await coached(client)
    response = await client.post(SESSIONS, json=message(journal=JOURNAL))
    assert response.headers["content-type"].startswith("text/event-stream")
    (session, *rest) = events(response)
    assert session == {"type": "session", "sessionId": session["sessionId"]}
    assert rest == [{"type": "text", "delta": "Sobre «No me cabe la sesión del miércoles»: vamos paso a paso."}, {"type": "done"}]


async def test_a_session_keeps_its_conversation(client, model):
    await coached(client)
    session_id = await started(client)
    response = await client.post(f"{SESSIONS}/{session_id}", json=message("¿Y el jueves?"))
    assert events(response)[0] == {"type": "session", "sessionId": session_id}
    assert model.histories[1] == [
        {"role": "user", "text": "No me cabe la sesión del miércoles"},
        {"role": "assistant", "text": "Sobre «No me cabe la sesión del miércoles»: vamos paso a paso."},
    ]

    detail = (await client.get(f"{SESSIONS}/{session_id}")).json()
    assert detail["sessionId"] == session_id
    assert detail["title"] == "No me cabe la sesión del miércoles"
    assert [(m["role"], m["text"]) for m in detail["messages"]] == [
        ("user", "No me cabe la sesión del miércoles"),
        ("assistant", "Sobre «No me cabe la sesión del miércoles»: vamos paso a paso."),
        ("user", "¿Y el jueves?"),
        ("assistant", "Sobre «¿Y el jueves?»: vamos paso a paso."),
    ]
    assert detail["createdAt"].endswith("Z") and detail["lastMessageAt"] >= detail["createdAt"]


async def test_a_session_whose_first_reply_failed_can_be_continued(client, model):
    await coached(client)
    replies = model.run

    async def failing(**_):
        raise RuntimeError("model down")

    model.run = failing
    response = await client.post(SESSIONS, json=message())
    session, *rest = events(response)
    assert rest == [{"type": "error", "code": "unavailable"}, {"type": "done"}]
    model.run = replies
    assert (await client.get(f"{SESSIONS}/{session['sessionId']}")).json()["messages"] == []
    assert (await client.post(f"{SESSIONS}/{session['sessionId']}", json=message())).status_code == 200


async def test_lists_sessions_most_recently_used_first(client, model):
    await coached(client)
    first = await started(client, "Primera " + "palabra " * 20)
    second = await started(client, "Segunda")
    await client.post(f"{SESSIONS}/{first}", json=message("Sigo con la primera"))

    page = (await client.get(SESSIONS, params={"limit": 1})).json()
    assert [s["sessionId"] for s in page["sessions"]] == [first] and page["hasMore"] is True
    assert page["sessions"][0]["title"].endswith("…") and len(page["sessions"][0]["title"]) == 80
    rest = (await client.get(SESSIONS, params={"limit": 1, "offset": 1})).json()
    assert [s["sessionId"] for s in rest["sessions"]] == [second] and rest["hasMore"] is False


async def test_sessions_belong_to_one_person(client, model):
    await coached(client)
    session_id = await started(client)

    client.uid = "user-2"
    await coached(client)
    assert (await client.get(SESSIONS)).json() == {"sessions": [], "hasMore": False}
    for response in [
        await client.get(f"{SESSIONS}/{session_id}"),
        await client.post(f"{SESSIONS}/{session_id}", json=message()),
        await client.get(f"{SESSIONS}/{MISSING}"),
        await client.post(f"{SESSIONS}/{MISSING}", json=message()),
        await client.get(f"{SESSIONS}/not-a-session"),
    ]:
        assert (response.status_code, response.json()) == (404, {"error": "not_found"})


async def test_a_refused_turn_opens_no_session(client, model):
    await ready(client, "health_data_processing")
    refused = await client.post(SESSIONS, json=message())
    assert (refused.status_code, refused.json()) == (403, {"error": "consent_required"})
    await consent(client, "ai_coach")
    refused = await client.post(SESSIONS, json=message())
    assert (refused.status_code, refused.json()) == (409, {"error": "state_required"})
    invalid = await client.post(SESSIONS, json={"message": ""})
    assert (invalid.status_code, invalid.json()) == (400, {"error": "invalid_request"})
    assert (await client.get(SESSIONS)).json()["sessions"] == []


async def test_the_daily_limit_counts_every_endpoint(client, model):
    await coached(client)
    session_id = await started(client)
    await client.post(f"{SESSIONS}/{session_id}", json=message())
    assert (await client.post("/v1/coach/messages", json=coach_body())).status_code == 200
    assert (await client.post(f"{SESSIONS}/{session_id}", json=message())).status_code == 200
    refused = await client.post(SESSIONS, json=message())
    assert (refused.status_code, refused.json()) == (429, {"error": "rate_limited"})


async def test_the_apps_endpoint_stays_and_its_conversations_are_listed(client, model):
    await coached(client)
    response = await client.post("/v1/coach/messages", json=coach_body())
    # The app's contract: no session event
    assert [event["type"] for event in events(response)] == ["text", "done"]
    (listed,) = (await client.get(SESSIONS)).json()["sessions"]
    assert listed["sessionId"] == coach_body()["conversationId"]
    assert app.openapi()["paths"]["/v1/coach/messages"]["post"]["deprecated"] is True
