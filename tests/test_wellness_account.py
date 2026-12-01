"""Onboarding questionnaire, consents, data export and account deletion."""
import pytest
from sqlalchemy import func, select

from core.models.chat import ChatMessage, Conversation
from core.models.user import UserProfile
from core.models.wellness import Consent, WellnessProfile
from core.schemas.contracts import CONSENT_VERSION

pytestmark = pytest.mark.asyncio

ANSWERS = {"goals": ["energy", "growth"], "values": ["presence"]}


async def register(client, **body):
    response = await client.post("/api/auth/register", json=body)
    assert response.status_code == 201, response.text


async def grant_health(client, granted=True):
    response = await client.put("/api/account/consents/health_data_processing", json={"granted": granted, "version": CONSENT_VERSION})
    assert response.status_code == 200, response.text


async def onboard(client, **answers):
    await register(client)
    await grant_health(client)
    response = await client.put("/api/wellness-profile", json={**ANSWERS, **answers})
    assert response.status_code == 201, response.text
    return response.json()


async def count(session_maker, model) -> int:
    async with session_maker() as session:
        return await session.scalar(select(func.count()).select_from(model))


async def test_options_are_public_and_defaults_are_valid(client):
    response = await client.get("/api/onboarding/options")
    assert response.status_code == 200
    options = response.json()
    assert [g["key"] for g in options["goals"]][:2] == ["energy", "sleep"]
    assert options["limits"] == {
        "goals": 2, "barriers": 2, "values": 2, "other_allergies": 10, "disliked_ingredients": 20,
    }
    assert "goals" not in options["defaults"]

    await register(client)
    await grant_health(client)
    response = await client.put("/api/wellness-profile", json={**options["defaults"], **ANSWERS})
    assert response.status_code == 201, response.text


async def test_wellness_requires_registration_and_health_consent(client):
    assert (await client.get("/api/wellness-profile")).status_code == 404

    await register(client)
    response = await client.put("/api/wellness-profile", json=ANSWERS)
    assert response.status_code == 403
    assert response.json()["detail"]["error"] == "consent_required"

    await grant_health(client)
    assert (await client.put("/api/wellness-profile", json=ANSWERS)).status_code == 201
    assert (await client.put("/api/wellness-profile", json=ANSWERS)).status_code == 200


async def test_profile_round_trip_and_me_reports_onboarded(client):
    await register(client, timezone="Europe/Madrid", locale="es-ES")
    me = (await client.get("/api/auth/me")).json()
    assert me["onboarded"] is False
    assert (me["timezone"], me["locale"]) == ("Europe/Madrid", "es-ES")

    body = await onboard_registered(client, strength_days=[4, 0, 4], age=33, weight=85, height=185)
    assert body["answers"]["strength_days"] == [0, 4]
    assert body["answers"]["name"] is None
    assert body["needs_professional_review"] is False

    stored = (await client.get("/api/wellness-profile")).json()
    assert stored["answers"] == body["answers"]
    assert (await client.get("/api/auth/me")).json()["onboarded"] is True


async def onboard_registered(client, **answers):
    await grant_health(client)
    response = await client.put("/api/wellness-profile", json={**ANSWERS, **answers})
    assert response.status_code == 201, response.text
    return response.json()


@pytest.mark.parametrize("answers", [
    {"goals": ["energy", "sleep", "growth"], "values": ["calm"]},  # Too many goals
    {"goals": [], "values": ["calm"]},
    {**ANSWERS, "goals": ["flying"]},
    {**ANSWERS, "wake": "07:00", "bed": "07:00"},
    {**ANSWERS, "rhythm": "fixed", "wake": "08:00", "bed": "22:00", "work_start": "14:00", "work_end": "23:00"},
    {**ANSWERS, "track_meals": True, "first_meal": "09:00", "last_meal": "09:00"},
    {**ANSWERS, "age": 0},
    {**ANSWERS, "capacity": [60] * 6},
    {**ANSWERS, "strength_days": [7]},
    {**ANSWERS, "wake": "7:00"},
    {**ANSWERS, "unknown_field": 1},
])
async def test_invalid_answers_are_rejected(client, answers):
    await register(client)
    await grant_health(client)
    assert (await client.put("/api/wellness-profile", json=answers)).status_code == 422


async def test_night_shifts_may_cross_midnight(client):
    await register(client)
    await grant_health(client)
    response = await client.put("/api/wellness-profile", json={
        **ANSWERS, "rhythm": "shifts", "wake": "14:30", "bed": "06:30", "work_start": "22:00", "work_end": "06:00",
    })
    assert response.status_code == 201, response.text


@pytest.mark.parametrize("answers", [{"health_flags": ["pregnancy"]}, {"age": 16}])
async def test_health_flags_and_minors_need_professional_review(client, answers):
    body = await onboard(client, **answers)
    assert body["needs_professional_review"] is True


async def test_patch_merges_and_validates_the_result(client):
    await onboard(client)

    response = await client.patch("/api/wellness-profile", json={"diet": "vegan", "wake": "07:00"})
    assert response.status_code == 200, response.text
    answers = response.json()["answers"]
    assert (answers["diet"], answers["wake"], answers["goals"]) == ("vegan", "07:00", ["energy", "growth"])

    assert (await client.patch("/api/wellness-profile", json={"bed": "07:00"})).status_code == 422
    assert (await client.patch("/api/wellness-profile", json={"unknown_field": 1})).status_code == 422
    assert (await client.get("/api/wellness-profile")).json()["answers"]["bed"] == "00:00"


async def test_consent_versions_and_withdrawal_deletes_health_data(client, session_maker):
    await onboard(client)

    consents = {c["consent_type"]: c for c in (await client.get("/api/account/consents")).json()}
    assert consents["health_data_processing"]["granted"] is True
    assert consents["terms"]["granted"] is False

    outdated = await client.put("/api/account/consents/terms", json={"granted": True, "version": "0"})
    assert outdated.status_code == 409

    await grant_health(client, granted=False)
    assert (await client.get("/api/wellness-profile")).status_code == 404
    assert (await client.put("/api/wellness-profile", json=ANSWERS)).status_code == 403
    assert await count(session_maker, Consent) == 2  # History kept as proof


async def test_users_cannot_see_each_other(client):
    await onboard(client, intent="private")
    client.uid = "user-2"
    await register(client)
    assert (await client.get("/api/wellness-profile")).status_code == 404
    export = (await client.get("/api/account/export")).json()
    assert export["wellness_profile"] is None


async def test_export_contains_all_user_data(client, session_maker):
    await onboard(client, intent="Más calma")
    async with session_maker() as session:
        conversation = Conversation(user_id="user-1", title="Hola")
        session.add(conversation)
        await session.flush()
        session.add(ChatMessage(conversation_id=conversation.id, role="user", content="Hola"))
        await session.commit()

    export = (await client.get("/api/account/export")).json()
    assert export["account"] == {"uid": "user-1", "email": "user-1@example.com"}
    assert export["wellness_profile"]["answers"]["intent"] == "Más calma"
    assert [c["consent_type"] for c in export["consents"]] == ["health_data_processing"]
    assert export["conversations"][0]["messages"][0]["content"] == "Hola"


async def test_delete_account_removes_data_then_firebase_user(client, session_maker, monkeypatch):
    deleted = []
    monkeypatch.setattr("core.routers.account.delete_firebase_user", deleted.append)
    await onboard(client)
    client.uid = "user-2"
    await onboard(client)
    client.uid = "user-1"

    assert (await client.delete("/api/account")).status_code == 204
    assert deleted == ["user-1"]
    async with session_maker() as session:
        assert await session.get(UserProfile, "user-1") is None
        assert await session.get(WellnessProfile, "user-1") is None
        assert await session.get(UserProfile, "user-2") is not None
    assert await count(session_maker, Consent) == 1


async def test_delete_account_reports_firebase_failure_and_can_retry(client, session_maker, monkeypatch):
    def fail(uid):
        raise RuntimeError("Firebase unavailable")

    await onboard(client)
    monkeypatch.setattr("core.routers.account.delete_firebase_user", fail)
    assert (await client.delete("/api/account")).status_code == 502
    assert await count(session_maker, UserProfile) == 0

    monkeypatch.setattr("core.routers.account.delete_firebase_user", lambda uid: None)
    assert (await client.delete("/api/account")).status_code == 204


async def test_register_rejects_invalid_timezone_and_locale(client):
    assert (await client.post("/api/auth/register", json={"timezone": "Mars/Base"})).status_code == 422
    assert (await client.post("/api/auth/register", json={"locale": "spanish"})).status_code == 422
