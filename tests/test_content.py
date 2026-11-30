"""Content library: recipes, exercises, workouts, sources and references."""
import pytest

from core.content import library
from core.schemas.contracts import CONSENT_VERSION

pytestmark = pytest.mark.asyncio


async def onboard(client, **answers):
    assert (await client.post("/api/auth/register", json={})).status_code == 201
    await client.put("/api/account/consents/health_data_processing", json={"granted": True, "version": CONSENT_VERSION})
    body = {"goals": ["energy"], "values": ["calm"], **answers}
    assert (await client.put("/api/wellness-profile", json=body)).status_code == 201


async def test_content_is_complete_and_consistent():
    recipes, exercises, sources = library.recipes(), library.exercises(), library.sources()
    assert (len(recipes), len(exercises), len(sources), len(library.evidence()), len(library.supplements())) == (302, 39, 7, 11, 13)
    assert all(r["sourceId"] in sources and r["imageIds"] for r in recipes.values())
    assert all(
        row["exerciseId"] in exercises
        for variants in library.workouts().values()
        for rows in variants.values()
        for row in rows
    )
    assert all(len(s["pages"]) == s["pageCount"] for s in sources.values())


async def test_content_requires_authentication(client):
    from core.main import app
    from core.utils.dependencies import get_current_user

    del app.dependency_overrides[get_current_user]
    assert (await client.get("/api/recipes")).status_code == 401


async def test_search_ignores_accents_and_searches_ingredients(client):
    body = (await client.get("/api/recipes", params={"q": "POCHE"})).json()
    assert "Tostadas de Aguacate con Huevo Poché" in [r["title"] for r in body["items"]]

    body = (await client.get("/api/recipes", params={"q": "garbanzos", "limit": 100})).json()
    assert body["total"] > 0
    assert all(
        "garbanzo" in library.fold(" ".join([r["title"], *library.recipes()[r["id"]]["ingredients"]]))
        for r in body["items"]
    )


async def test_filters_and_pagination(client):
    lunch = (await client.get("/api/recipes", params={"slot": "lunch", "limit": 100})).json()
    assert lunch["total"] == 132  # 60 lunches + 72 main dishes
    assert {r["category"] for r in lunch["items"]} == {"lunch", "main"}

    page = (await client.get("/api/recipes", params={"source": "bowls", "limit": 10, "offset": 20})).json()
    assert page["total"] == 25 and len(page["items"]) == 5

    assert (await client.get("/api/recipes", params={"source": "exercise"})).status_code == 422
    assert (await client.get("/api/recipes", params={"limit": 101})).status_code == 422


async def test_compatible_filter_uses_the_eating_pattern(client):
    assert (await client.get("/api/recipes", params={"compatible": True})).status_code == 409

    await onboard(client, diet="vegan")
    body = (await client.get("/api/recipes", params={"compatible": True, "limit": 100})).json()
    assert body["total"] == 88
    assert {r["diet"] for r in body["items"]} == {"vegan"}

    await client.patch("/api/wellness-profile", json={"allergens": ["tree_nuts"]})
    body = (await client.get("/api/recipes", params={"compatible": True, "limit": 100})).json()
    assert 0 < body["total"] < 88


async def test_recipe_detail_has_images_and_declared_nutrition(client, monkeypatch):
    monkeypatch.setattr(library, "get_settings", lambda: type("S", (), {"media_base_url": "https://cdn.example/eden/"})())
    recipe = (await client.get("/api/recipes/breakfast-7")).json()
    assert recipe["source_title"] == "Desayunos"
    assert recipe["nutrition"]["kcal"] == [320.0, 320.0]
    image = recipe["images"][0]
    assert image["url"] == f"https://cdn.example/eden/{image['id']}.webp"
    assert image["thumbnail_url"] == f"https://cdn.example/eden/thumbs/{image['id']}.webp"
    assert (await client.get("/api/recipes/nope")).status_code == 404


async def test_exercises_and_workouts(client):
    core = (await client.get("/api/exercises", params={"category": "core"})).json()
    assert len(core) == 5
    exercise = (await client.get("/api/exercises/ex-5")).json()
    assert exercise["title"].startswith("Sentadilla con Barra")
    assert exercise["series"] and exercise["objective"] and len(exercise["methods"][0]["steps"]) >= 2
    variants = (await client.get("/api/exercises/ex-18")).json()["methods"]
    assert [m["variant"] for m in variants] == ["Dominadas Asistidas con máquina", "Remo Invertido - Inverted Row"]

    workout = (await client.get("/api/workouts/B", params={"equipment": "gym"})).json()
    assert [e["exercise_id"] for e in workout["exercises"]] == ["ex-7", "ex-9", "ex-10", "ex-14"]
    assert workout["source_page"] == 45 and len(workout["notes"]) == 1
    home = (await client.get("/api/workouts/A", params={"equipment": "home"})).json()
    assert home["exercises"][0]["title"] == "Sentadilla con peso corporal"
    assert (await client.get("/api/workouts/C")).status_code == 422


async def test_sources_pages_and_evidence(client):
    sources = {s["id"]: s for s in (await client.get("/api/sources")).json()}
    assert sources["airfryer"]["recipe_count"] == 47
    assert sources["exercise"]["exercise_count"] == 39

    page = (await client.get("/api/sources/breakfast/pages/7")).json()
    assert "Aguacate" in page["text"] and page["page_count"] == 70
    assert (await client.get("/api/sources/breakfast/pages/71")).status_code == 404

    evidence = (await client.get("/api/evidence")).json()
    assert [e["id"] for e in evidence][:2] == ["activity", "diet"]
    assert {"timing", "storage"} <= {e["id"] for e in evidence}
    assert all(e["sources"] for e in evidence)
    cold = (await client.get("/api/evidence/cold")).json()
    assert len(cold["sources"]) == 2


async def test_supplements(client):
    supplements = {s["id"]: s for s in (await client.get("/api/supplements")).json()}
    assert sorted(s["id"] for s in supplements.values() if s["caffeine_mg"] > 0) == ["coffee", "coffee-with-milk", "matcha"]
    assert supplements["vegan-protein-isolate"]["diet"] == "vegan"
    assert all((s["caution_text"] is not None) == bool(s["cautions"]) for s in supplements.values())
    whey = (await client.get("/api/supplements/whey-isolate")).json()
    assert whey["allergens"] == ["milk"] and whey["review_status"] == "draft"
    assert (await client.get("/api/supplements/nope")).status_code == 404
