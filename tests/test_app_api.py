"""
The app's API on this backend (/v1/me and /v1/coach): the state document, consents and the coach,
with the paths, bodies and error codes of the app's apps/api/test/http.test.ts.
"""
import json

import pytest
from sqlalchemy import func, select

from core.coach.agent import run_tool
from core.config import get_settings
from core.main import app
from core.models.chat import ChatMessage, Conversation
from core.models.state import UserStateDocument
from core.routers.coach import CoachEngine, get_coach_engine
from core.schemas.contracts import CONSENT_VERSION
from tests.domain_fixtures import build_profile
from tests.test_coach import FakeClassifier

pytestmark = pytest.mark.asyncio

CONVERSATION = "6f1d3a52-7f3e-4f5e-9a55-2f0a4e6d1c11"
JOURNAL = [{"date": "2026-11-23", "gratitude": ["Un paseo"], "text": "Buen día.", "areas": ["body"], "truncated": False}]


def user_state(updated_at="2026-11-23T10:00:00.000Z", **extra) -> dict:
    return {
        "profile": build_profile(),
        "adjustments": {"2026-11-23": {"lightDays": [2]}},
        "completions": {"2026-11-23": ["strength"]},
        "checkIns": [{"date": "2026-11-23", "energy": 7, "rest": "good"}],
        "reviews": [{"weekStart": "2026-11-16", "ease": "ok", "next": "maintain", "note": "", "completedBlocks": 10, "totalBlocks": 20}],
        "updatedAt": updated_at,
        **extra,
    }


def coach_body(message="No me cabe la sesión del miércoles", **extra) -> dict:
    return {"conversationId": CONVERSATION, "message": message, "date": "2026-11-24", "timeZone": "Europe/Madrid", **extra}


class ReplyingModel:
    """Reads the shared diary through its tool, then answers."""

    def __init__(self):
        self.journal_reads = []

    async def run(self, tools, on_text, **_):
        content, _ = run_tool(next(t for t in tools if t.name == "get_journal"), "get_journal", {})
        self.journal_reads.append(json.loads(content)["shared"])
        on_text("Te propongo mover la sesión.")
        return "Te propongo mover la sesión."


@pytest.fixture
def model(client):
    replying = ReplyingModel()
    app.dependency_overrides[get_coach_engine] = lambda: CoachEngine(model=replying, classifier=FakeClassifier(), daily_limit=3)
    return replying


async def register(client):
    assert (await client.post("/api/auth/register", json={})).status_code == 201


async def consent(client, purpose, granted=True, version=CONSENT_VERSION):
    return await client.post("/v1/me/consents", json={"purpose": purpose, "version": version, "granted": granted})


async def ready(client, *purposes):
    await register(client)
    for purpose in purposes:
        assert (await consent(client, purpose)).status_code == 204


def events(response) -> list[dict]:
    return [json.loads(line[6:]) for line in response.text.splitlines() if line.startswith("data: ")]


async def count(session_maker, model) -> int:
    async with session_maker() as session:
        return await session.scalar(select(func.count()).select_from(model))


async def test_state_needs_consent_and_last_write_wins(client):
    await register(client)
    assert (await client.put("/v1/me/state", json=user_state())).json() == {"error": "consent_required"}
    assert (await consent(client, "health_data_processing")).status_code == 204

    assert (await client.get("/v1/me/state")).status_code == 404
    assert (await client.put("/v1/me/state", json=user_state())).status_code == 204
    older = await client.put("/v1/me/state", json=user_state("2026-11-22T10:00:00.000Z"))
    assert (older.status_code, older.json()) == (409, {"error": "stale"})
    assert (await client.put("/v1/me/state", json={"profile": {}})).json() == {"error": "invalid_state"}

    stored = (await client.get("/v1/me/state")).json()
    # As the app writes it: unset optional fields are absent, never null
    assert stored["adjustments"] == {"2026-11-23": {"lightDays": [2]}}
    assert "balance" not in stored["reviews"][0]
    assert stored["profile"]["commitments"] == []
    # Documents from before the diary was synced stay valid, and do not come back with an empty diary
    assert "journal" not in stored


async def test_the_diary_is_kept_in_the_account_and_exported(client):
    await ready(client, "health_data_processing")
    entry = {
        "id": "2026-11-23", "date": "2026-11-23", "gratitude": ["Un paseo con mi hermana"], "text": "Hoy he dormido mejor.",
        "areas": ["body", "relationships"], "updatedAt": "2026-11-23T21:00:00.000Z",
    }
    assert (await client.put("/v1/me/state", json=user_state(journal=[entry]))).status_code == 204

    (stored,) = (await client.get("/v1/me/state")).json()["journal"]
    assert {key: value for key, value in stored.items() if key != "updatedAt"} == {key: value for key, value in entry.items() if key != "updatedAt"}
    assert stored["updatedAt"].startswith("2026-11-23T21:00:00")
    assert "promptId" not in stored
    assert (await client.get("/v1/me/export")).json()["state"]["journal"][0]["text"] == "Hoy he dormido mejor."
    too_long = {**entry, "text": "x" * 4001}
    assert (await client.put("/v1/me/state", json=user_state("2026-11-24T10:00:00.000Z", journal=[too_long]))).json() == {"error": "invalid_state"}


async def test_consents_use_the_apps_purposes_and_version(client):
    await register(client)
    assert (await consent(client, "ai_coach", version="2020-01-01")).json() == {"error": "invalid_consent"}
    assert (await consent(client, "terms")).status_code == 400  # Backend-only, under /api/account/consents
    # The diary is read under ai_coach since 2026-11-30.2; its old purpose is no longer accepted
    assert (await consent(client, "journal_ai")).status_code == 400
    assert (await consent(client, "ai_coach")).status_code == 204

    body = (await client.get("/v1/me/consents")).json()
    assert body["version"] == CONSENT_VERSION
    assert body["purposes"] == ["health_data_processing", "ai_coach"]
    assert body["current"]["ai_coach"]["granted"] is True
    assert body["current"]["ai_coach"]["decidedAt"].endswith("Z")


async def test_withdrawing_health_data_erases_the_state_and_conversations(client, session_maker, model):
    await ready(client, "health_data_processing", "ai_coach")
    await client.put("/v1/me/state", json=user_state())
    await client.post("/v1/coach/messages", json=coach_body())
    assert await count(session_maker, ChatMessage) == 2

    assert (await consent(client, "health_data_processing", granted=False)).status_code == 204
    assert await count(session_maker, UserStateDocument) == 0
    assert await count(session_maker, Conversation) == 0


async def test_coach_requires_both_consents_for_the_current_version(client, model):
    await ready(client, "health_data_processing")
    response = await client.post("/v1/coach/messages", json=coach_body())
    assert (response.status_code, response.json()) == (403, {"error": "consent_required"})


async def test_coach_requires_the_synced_state(client, model):
    await ready(client, "health_data_processing", "ai_coach")
    response = await client.post("/v1/coach/messages", json=coach_body())
    assert (response.status_code, response.json()) == (409, {"error": "state_required"})


async def test_coach_streams_events_over_sse(client, model):
    await ready(client, "health_data_processing", "ai_coach")
    await client.put("/v1/me/state", json=user_state())
    response = await client.post("/v1/coach/messages", json=coach_body())
    assert response.headers["content-type"].startswith("text/event-stream")
    assert events(response) == [
        {"type": "tool", "name": "get_journal"},
        {"type": "text", "delta": "Te propongo mover la sesión."},
        {"type": "done"},
    ]


async def test_coach_reads_the_diary_the_app_sends_under_the_coach_consent(client, model):
    await ready(client, "health_data_processing", "ai_coach")
    await client.put("/v1/me/state", json=user_state())
    await client.post("/v1/coach/messages", json=coach_body())
    await client.post("/v1/coach/messages", json=coach_body(journal=JOURNAL))
    assert model.journal_reads == [False, True]


async def test_coach_rejects_diary_entries_beyond_the_sharing_limits(client, model):
    await ready(client, "health_data_processing", "ai_coach")
    too_long = [{**JOURNAL[0], "text": "a" * 2000}]
    response = await client.post("/v1/coach/messages", json=coach_body(journal=too_long))
    assert (response.status_code, response.json()) == (400, {"error": "invalid_request"})


async def test_coach_enforces_the_daily_limit(client, model):
    await ready(client, "health_data_processing", "ai_coach")
    await client.put("/v1/me/state", json=user_state())
    for _ in range(3):
        assert (await client.post("/v1/coach/messages", json=coach_body())).status_code == 200
    response = await client.post("/v1/coach/messages", json=coach_body())
    assert (response.status_code, response.json()) == (429, {"error": "rate_limited"})


async def test_coach_conversations_belong_to_one_person(client, model):
    await ready(client, "health_data_processing", "ai_coach")
    await client.put("/v1/me/state", json=user_state())
    await client.post("/v1/coach/messages", json=coach_body())

    client.uid = "user-2"
    await ready(client, "health_data_processing", "ai_coach")
    await client.put("/v1/me/state", json=user_state())
    response = await client.post("/v1/coach/messages", json=coach_body())
    assert (response.status_code, response.json()) == (404, {"error": "not_found"})


async def test_coach_is_unavailable_without_an_api_key(client, monkeypatch):
    monkeypatch.setattr(get_settings(), "anthropic_api_key", "")
    await ready(client, "health_data_processing", "ai_coach")
    assert (await client.post("/v1/coach/messages", json=coach_body())).status_code == 503
