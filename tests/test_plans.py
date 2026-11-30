"""Weekly plans API."""
from datetime import date, datetime, timedelta, timezone

import pytest
from sqlalchemy import func, select

from core.content import library
from core.models.plan import PlanWeek
from core.planning import engine
from core.services.planning import monday_of
from core.schemas.contracts import CONSENT_VERSION

pytestmark = pytest.mark.asyncio

ANSWERS = {"goals": ["energy"], "values": ["calm"]}
MONDAY = monday_of(datetime.now(timezone.utc).date())  # Users without a timezone plan in UTC


async def onboard(client, **answers):
    assert (await client.post("/api/auth/register", json={})).status_code == 201
    await client.put("/api/account/consents/health_data_processing", json={"granted": True, "version": CONSENT_VERSION})
    response = await client.put("/api/wellness-profile", json={**ANSWERS, **answers})
    assert response.status_code == 201, response.text


async def plans(session_maker) -> int:
    async with session_maker() as session:
        return await session.scalar(select(func.count()).select_from(PlanWeek))


def day_of(week: dict, index: int) -> str:
    return (date.fromisoformat(week["week_start"]) + timedelta(days=index)).isoformat()


async def test_plans_require_onboarding(client):
    assert (await client.post("/api/auth/register", json={})).status_code == 201
    assert (await client.get("/api/plans/weeks/current")).status_code == 409


async def test_current_week_is_created_once_and_stored(client, session_maker):
    await onboard(client)
    week = (await client.get("/api/plans/weeks/current")).json()
    assert week["week_start"] == MONDAY.isoformat()
    assert [d["day"] for d in week["days"]] == list(range(7))
    assert week["metrics"]["strength_sessions"] == 2
    action = week["days"][0]["actions"][0]
    assert action["start_time"] and action["end_time"]

    again = (await client.get(f"/api/plans/weeks/{MONDAY.isoformat()}")).json()
    assert again["generated_at"] == week["generated_at"]
    assert await plans(session_maker) == 1

    day = (await client.get(f"/api/plans/days/{day_of(week, 2)}")).json()
    assert day == week["days"][2]


async def test_week_limits(client, session_maker):
    await onboard(client)
    assert (await client.get(f"/api/plans/weeks/{(MONDAY + timedelta(days=1)).isoformat()}")).status_code == 422
    assert (await client.get(f"/api/plans/weeks/{(MONDAY + timedelta(weeks=9)).isoformat()}")).status_code == 422
    assert (await client.get(f"/api/plans/weeks/{(MONDAY + timedelta(weeks=8)).isoformat()}")).status_code == 200
    assert (await client.get(f"/api/plans/weeks/{(MONDAY - timedelta(weeks=1)).isoformat()}")).status_code == 404
    assert (await client.get("/api/plans/weeks/last-week")).status_code == 422


async def test_recipe_rotation_changes_from_week_to_week(client):
    await onboard(client)
    this_week = (await client.get("/api/plans/weeks/current")).json()
    next_week = (await client.get(f"/api/plans/weeks/{(MONDAY + timedelta(weeks=1)).isoformat()}")).json()
    recipes = lambda week: [m["recipe_id"] for d in week["days"] for m in d["meals"]]
    assert recipes(this_week) != recipes(next_week)


async def test_light_day_keeps_training_and_food(client):
    await onboard(client, learn_days=[0], connection_days=[0], capacity=[180] * 7)
    week = (await client.get("/api/plans/weeks/current")).json()
    monday = day_of(week, 0)
    assert {"learn", "connect"} <= {a["id"] for a in week["days"][0]["actions"]}

    light = (await client.patch(f"/api/plans/days/{monday}", json={"light": True})).json()
    ids = {a["id"] for a in light["actions"]}
    assert light["light"] is True and "strength" in ids and not ids & {"learn", "connect"}

    restored = (await client.patch(f"/api/plans/days/{monday}", json={"light": False})).json()
    assert {"learn", "connect"} <= {a["id"] for a in restored["actions"]}


async def test_moving_a_routine(client):
    await onboard(client, learn_days=[0], capacity=[180] * 7)
    monday = MONDAY.isoformat()

    moved = (await client.patch(f"/api/plans/days/{monday}/tasks/learn", json={"start": "21:00"})).json()
    learn = next(a for a in moved["actions"] if a["id"] == "learn")
    assert learn["start_time"] == "21:00"

    clash = (await client.patch(f"/api/plans/days/{monday}/tasks/learn", json={"start": "10:00"})).json()
    pending = next(u for u in clash["unplaced"] if u["id"] == "learn")
    assert "10:00" in pending["reason"]

    back = (await client.patch(f"/api/plans/days/{monday}/tasks/learn", json={"start": None})).json()
    assert "learn" in {a["id"] for a in back["actions"]}

    assert (await client.patch(f"/api/plans/days/{monday}/tasks/sauna", json={"start": "21:00"})).status_code == 404
    assert (await client.patch(f"/api/plans/days/{monday}/tasks/learn", json={"start": "9pm"})).status_code == 422


async def test_choosing_meals(client):
    await onboard(client, diet="vegetarian")
    monday = MONDAY.isoformat()
    vegan_dinner = next(r for r in library.recipes().values() if r["category"] == "dinner" and r["diet"] == "vegan")

    day = (await client.put(f"/api/plans/days/{monday}/meals/dinner", json={"recipe_id": vegan_dinner["id"], "portion": 2})).json()
    dinner = next(m for m in day["meals"] if m["slot"] == "dinner")
    assert (dinner["recipe_id"], dinner["portion"]) == (vegan_dinner["id"], 2)

    meat = next(r for r in library.recipes().values() if r["category"] == "dinner" and r["diet"] == "varied")
    response = await client.put(f"/api/plans/days/{monday}/meals/dinner", json={"recipe_id": meat["id"]})
    assert response.status_code == 409
    assert response.json()["detail"]["reasons"][0]["reason"] == "diet"

    breakfast = next(r for r in library.recipes().values() if r["category"] == "breakfast")
    assert (await client.put(f"/api/plans/days/{monday}/meals/dinner", json={"recipe_id": breakfast["id"]})).status_code == 409
    airfryer = next(r for r in library.recipes().values() if r["requiresAirfryer"] and r["diet"] != "varied")
    assert (await client.put(f"/api/plans/days/{monday}/meals/lunch", json={"recipe_id": airfryer["id"]})).json()["detail"]["error"] == "needs_airfryer"
    assert (await client.put(f"/api/plans/days/{monday}/meals/dinner", json={"recipe_id": "nope"})).status_code == 404
    assert (await client.put(f"/api/plans/days/{monday}/meals/dinner", json={"portion": 4})).status_code == 422

    automatic = (await client.put(f"/api/plans/days/{monday}/meals/dinner", json={"recipe_id": None})).json()
    assert next(m for m in automatic["meals"] if m["slot"] == "dinner")["recipe_id"] != vegan_dinner["id"]


async def test_profile_changes_regenerate_upcoming_weeks_only(client, session_maker):
    await onboard(client)
    await client.get("/api/plans/weeks/current")
    past = PlanWeek(user_id="user-1", week_start=MONDAY - timedelta(weeks=1), engine_version=1, days=[{"marker": True}])
    async with session_maker() as session:
        session.add(past)
        await session.commit()

    await client.patch("/api/wellness-profile", json={"diet": "vegan"})
    week = (await client.get("/api/plans/weeks/current")).json()
    assert all(library.recipes()[m["recipe_id"]]["diet"] == "vegan" for d in week["days"] for m in d["meals"] if m["recipe_id"])
    async with session_maker() as session:
        assert (await session.get(PlanWeek, past.id)).days == [{"marker": True}]


async def test_plans_are_deleted_with_the_profile_consent_or_account(client, session_maker, monkeypatch):
    monkeypatch.setattr("core.routers.account.delete_firebase_user", lambda uid: None)
    for cleanup in (
        lambda: client.delete("/api/wellness-profile"),
        lambda: client.put("/api/account/consents/health_data_processing", json={"granted": False, "version": CONSENT_VERSION}),
        lambda: client.delete("/api/account"),
    ):
        client.uid = f"user-{id(cleanup)}"
        await onboard(client)
        await client.get("/api/plans/weeks/current")
        export = (await client.get("/api/account/export")).json()
        assert len(export["plans"]) == 1
        assert (await cleanup()).status_code in (200, 204)
        assert await plans(session_maker) == 0


async def test_calendar_export(client):
    await onboard(client)
    response = await client.get("/api/plans/weeks/current/calendar.ics")
    assert response.headers["content-type"].startswith("text/calendar")
    body = response.text
    assert body.startswith("BEGIN:VCALENDAR\r\n") and body.endswith("END:VCALENDAR\r\n")
    assert all(len(line.encode()) <= 75 for line in body.split("\r\n"))
    assert "Tiempo libre" not in body
    assert f"DTSTART:{MONDAY.strftime('%Y%m%d')}T" in body


async def test_explanation_and_preview(client, session_maker):
    await onboard(client)
    explanation = (await client.get("/api/plans/weeks/current/explanation")).json()
    assert [e["title"] for e in explanation][0] == "Sesiones completas"

    assert await plans(session_maker) == 1  # The explanation created the current week

    preview = await client.post("/api/wellness-profile/preview", json={**ANSWERS, "strength_days": [0, 2, 4]})
    assert preview.status_code == 200
    assert preview.json()["metrics"]["strength_sessions"] == 3
    assert await plans(session_maker) == 1  # Previews are never stored
    client.uid = "user-2"
    assert (await client.post("/api/auth/register", json={})).status_code == 201
    assert (await client.post("/api/wellness-profile/preview", json=ANSWERS)).status_code == 403


async def test_meal_without_compatible_recipe_stays_unassigned():
    from core.schemas.wellness import WellnessAnswers

    strict = WellnessAnswers(**ANSWERS, diet="vegan", allergens=["gluten", "soy"]).model_dump(mode="json")
    assert not library.candidate_recipes(strict, "breakfast")
    monday = engine.generate_week(strict, MONDAY)[0]
    breakfast = next(m for m in monday["meals"] if m["slot"] == "breakfast")
    assert breakfast["recipe_id"] is None
    assert any("Desayuno: no hay recetas compatibles" in n for n in monday["notices"])
    meal = next(a for a in monday["actions"] if a["id"] == "meal-breakfast")
    assert meal["description"] == "Elegir una receta compatible"
