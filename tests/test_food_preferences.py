"""Diets, allergens, other allergies and disliked ingredients."""
import pytest

from core.content import library
from core.schemas.wellness import WellnessAnswers
from core.schemas.contracts import CONSENT_VERSION

pytestmark = pytest.mark.asyncio

BASE = {"goals": ["energy"], "values": ["calm"]}


def compatible(**answers) -> list[dict]:
    profile = WellnessAnswers(**BASE, **answers).model_dump(mode="json")
    return [r for r in library.recipes().values() if library.recipe_compatible(r, profile)]


async def test_every_recipe_has_allergen_tags_and_titles():
    keys = set(library.allergens())
    assert len(keys) == 14
    for recipe in library.recipes().values():
        tags = recipe["allergens"]
        assert recipe["title"].strip()
        assert recipe["allergenStatus"] == "reviewed"
        assert set(tags["contains"] + tags["conditional"] + tags["toVerify"]) <= keys
    assert library.recipes()["dinner-72"]["title"] == "Ensalada de Aguacate y Garbanzos (5 Ingredientes)"


async def test_diets_are_nested_from_broadest_to_strictest():
    varied, pescetarian, vegetarian, vegan = (
        {r["id"] for r in compatible(diet=d)} for d in ("varied", "pescetarian", "vegetarian", "vegan")
    )
    assert (len(varied), len(pescetarian), len(vegetarian), len(vegan)) == (302, 222, 184, 88)
    assert vegan < vegetarian < pescetarian < varied
    assert "airfryer-37" not in pescetarian  # Torreznos
    assert {"lunch-44", "airfryer-10"} <= vegan  # Lentil burgers are not meat
    assert "lunch-63" in pescetarian  # Anchovy paste is fish, not meat


@pytest.mark.parametrize("recipe_id", ["snack-19", "snack-28", "snack-47", "airfryer-36"])
async def test_book_vegan_label_is_downgraded_when_it_contains_milk(recipe_id):
    recipe = library.recipes()[recipe_id]
    assert recipe["sourceDietLabel"] == "vegana"
    assert recipe["diet"] == "vegetarian" and "milk" in recipe["allergens"]["contains"]


async def test_no_vegan_recipe_contains_animal_products():
    animal = {"milk", "eggs", "fish", "crustaceans", "molluscs"}
    assert [r["id"] for r in library.recipes().values() if r["diet"] == "vegan" and animal & set(r["allergens"]["contains"])] == []


@pytest.mark.parametrize("relation", ["contains", "conditional", "toVerify"])
async def test_allergens_exclude_every_relation(relation):
    excluded = {r["id"] for r in library.recipes().values() if "eggs" in r["allergens"][relation]}
    assert excluded
    assert not excluded & {r["id"] for r in compatible(allergens=["eggs"])}


async def test_gluten_free_and_lactose_free_use_allergens():
    for key in ("gluten", "milk"):
        for recipe in compatible(allergens=[key]):
            tags = recipe["allergens"]
            assert key not in tags["contains"] + tags["conditional"] + tags["toVerify"]


async def test_other_allergies_and_dislikes_match_words_without_accents():
    recipes = compatible(disliked_ingredients=["Champiñón"])
    assert not [r for r in recipes if "champinon" in library.fold(" ".join([r["title"], *r["ingredients"]]))]
    avocado = compatible(other_allergies=["aguacate"])
    assert 0 < len(avocado) < 302
    assert not [r for r in avocado if "aguacate" in library.fold(" ".join([r["title"], *r["ingredients"]]))]
    # Word match: "pera" must not exclude "pimienta" or "esperar"
    assert "breakfast-7" in {r["id"] for r in compatible(disliked_ingredients=["pera"])}


async def test_candidates_respect_preferences_slot_and_airfryer():
    profile = WellnessAnswers(**BASE, diet="vegan", allergens=["soy"]).model_dump(mode="json")
    lunch = library.candidate_recipes(profile, "lunch")
    assert lunch
    assert all(r["autoEligible"] and not r["requiresAirfryer"] for r in lunch)
    assert all(library.recipe_compatible(r, profile) for r in lunch)

    with_airfryer = library.candidate_recipes({**profile, "airfryer": True}, "lunch")
    assert {r["sourceId"] for r in with_airfryer} > {r["sourceId"] for r in lunch}

    strict = WellnessAnswers(**BASE, diet="vegan", allergens=list(library.allergens())).model_dump(mode="json")
    for recipe in library.candidate_recipes(strict, "dinner"):
        tags = recipe["allergens"]
        assert recipe["diet"] == "vegan" and not tags["contains"] + tags["conditional"] + tags["toVerify"]


async def test_questionnaire_validates_food_preferences(client):
    assert (await client.post("/api/auth/register", json={})).status_code == 201
    await client.put("/api/account/consents/health_data_processing", json={"granted": True, "version": CONSENT_VERSION})

    response = await client.put("/api/wellness-profile", json={
        **BASE,
        "diet": "pescetarian",
        "allergens": ["milk", "milk"],
        "disliked_ingredients": [" Cilantro ", "cilantro", "Brócoli"],
    })
    assert response.status_code == 201, response.text
    answers = response.json()["answers"]
    assert answers["allergens"] == ["milk"]
    assert answers["disliked_ingredients"] == ["Cilantro", "Brócoli"]

    for invalid in ({"diet": "own"}, {"allergens": ["nuts"]}, {"other_allergies": ["x"]},
                    {"disliked_ingredients": ["a" * 41]}, {"disliked_ingredients": [f"ingrediente {i}" for i in range(21)]}):
        assert (await client.patch("/api/wellness-profile", json=invalid)).status_code == 422, invalid

    options = (await client.get("/api/onboarding/options")).json()
    assert [d["key"] for d in options["diets"]] == ["varied", "pescetarian", "vegetarian", "vegan"]
    assert len(options["allergens"]) == 14
    assert options["limits"]["disliked_ingredients"] == 20


async def test_recipe_detail_explains_compatibility(client):
    detail = (await client.get("/api/recipes/breakfast-7")).json()
    assert detail["compatibility"] is None
    assert detail["allergen_info"]["contains"] == ["gluten", "eggs"]
    assert "review_status" not in detail["allergen_info"]

    assert (await client.post("/api/auth/register", json={})).status_code == 201
    await client.put("/api/account/consents/health_data_processing", json={"granted": True, "version": CONSENT_VERSION})
    await client.put("/api/wellness-profile", json={**BASE, "diet": "vegan", "allergens": ["soy"]})

    compatibility = (await client.get("/api/recipes/breakfast-7")).json()["compatibility"]
    assert compatibility["compatible"] is False
    assert compatibility["reasons"] == [
        {"reason": "diet", "detail": "vegan", "relation": None},
        {"reason": "allergen", "detail": "soy", "relation": "conditional"},
    ]
