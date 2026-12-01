"""
Content library: recipes, exercises, strength sessions, supplements, source documents and references.

Loaded once from core/content/data and served from memory. The backend is the single source of
content: the app builds its catalog from the same files. Images live in object storage; see media_url().
"""
import json
import re
import unicodedata
from functools import lru_cache
from pathlib import Path
from typing import Any

from core.config import get_settings

DATA_DIR = Path(__file__).parent / "data"

# From least to most restrictive: each diet allows everything the next one allows (as @eden/domain)
DIETS = ("varied", "pescetarian", "vegetarian", "vegan")
ALLERGEN_RELATIONS = ("contains", "conditional", "toVerify")

# Session structure for the strength workouts (Exercise Plan, initial phase)
WORKOUT_SESSIONS: dict[str, dict[str, Any]] = {
    "A": {
        "source_page": 44,
        "complementary": "Plancha: 3 series de 30 segundos.",
        "cooldown": "Estiramiento de isquiotibiales y cuádriceps.",
    },
    "B": {
        "source_page": 45,
        "complementary": "Elevaciones de piernas: 3 series de 15 repeticiones.",
        "cooldown": "Estiramiento de cuádriceps y pecho.",
    },
}
WORKOUT_WARMUP = "Rotaciones de hombros, círculos de brazos y gato-vaca."
WORKOUT_SOURCE_MINUTES = 40
WORKOUT_NOTES = {
    "home": "La opción sin gimnasio puede necesitar material estable, una barra o asistencia. "
            "Comprueba el montaje antes de elegir una variante.",
    "B:gym": "La sesión pide peso muerto rumano con mancuernas. La ficha técnica enlazada describe "
             "el peso muerto con barra: consulta la variante con un entrenador.",
}


def _load(name: str) -> Any:
    return json.loads((DATA_DIR / name).read_text(encoding="utf-8"))


@lru_cache
def recipes() -> dict[str, dict[str, Any]]:
    return {r["id"]: r for r in _load("recipes.json")}


@lru_cache
def exercises() -> dict[str, dict[str, Any]]:
    return {e["id"]: e for e in _load("exercises.json")}


@lru_cache
def workouts() -> dict[str, dict[str, list[dict[str, str]]]]:
    return _load("workouts.json")


@lru_cache
def sources() -> dict[str, dict[str, Any]]:
    return {s["id"]: s for s in _load("sources.json")}


@lru_cache
def allergens() -> dict[str, dict[str, Any]]:
    return {a["key"]: a for a in _load("allergens.json")}


@lru_cache
def evidence() -> dict[str, dict[str, Any]]:
    return _load("evidence.json")


@lru_cache
def supplements() -> dict[str, dict[str, Any]]:
    return {s["id"]: s for s in _load("supplements.json")}


def fold(text: str) -> str:
    """Lowercase without accents, for search."""
    return "".join(
        c for c in unicodedata.normalize("NFD", text) if unicodedata.category(c) != "Mn"
    ).lower()


def media_url(image_id: str, thumbnail: bool = False) -> str:
    """Public URL of an image in the media storage."""
    base = get_settings().media_base_url.rstrip("/")
    return f"{base}/thumbs/{image_id}.webp" if thumbnail else f"{base}/{image_id}.webp"


def fits_diet(item: dict[str, Any], diet: str) -> bool:
    """True when the item (a recipe or a supplement) is at least as restrictive as the person's diet."""
    return DIETS.index(item["diet"]) >= DIETS.index(diet)


def _mentions(text: str, term: str) -> bool:
    """Whole-word (or word-prefix, for plurals) match, ignoring case and accents."""
    return re.search(rf"\b{re.escape(fold(term))}", text) is not None


def recipe_exclusions(recipe: dict[str, Any], answers: dict[str, Any]) -> list[dict[str, str]]:
    """
    Why a recipe does not fit the user's food preferences. Empty means compatible.

    Allergens are conservative: a recipe is excluded if it contains the allergen, may contain it
    through an optional ingredient, or depends on a product that has to be checked.
    """
    reasons = []
    diet = answers.get("diet", "varied")
    if not fits_diet(recipe, diet):
        reasons.append({"reason": "diet", "detail": diet})

    for allergen in answers.get("allergens", []):
        for relation in ALLERGEN_RELATIONS:
            if allergen in recipe["allergens"][relation]:
                reasons.append({"reason": "allergen", "detail": allergen, "relation": relation})
                break

    text = fold(" ".join([recipe["title"], *recipe["ingredients"]]))
    for reason, field in (("other_allergy", "other_allergies"), ("disliked_ingredient", "disliked_ingredients")):
        for term in answers.get(field, []):
            if _mentions(text, term):
                reasons.append({"reason": reason, "detail": term})
    return reasons


def recipe_compatible(recipe: dict[str, Any], answers: dict[str, Any]) -> bool:
    """Whether a recipe fits the user's diet, allergies and dislikes."""
    return not recipe_exclusions(recipe, answers)


def recipe_matches_slot(recipe: dict[str, Any], slot: str) -> bool:
    """Main dishes (airfryer, bowls) are valid for lunch and dinner."""
    return recipe["category"] == slot or (slot in ("lunch", "dinner") and recipe["category"] == "main")


def candidate_recipes(answers: dict[str, Any], slot: str) -> list[dict[str, Any]]:
    """Recipes the plan may pick automatically for a meal. Empty means the meal stays unassigned."""
    return [
        recipe
        for recipe in recipes().values()
        if recipe["autoEligible"]
        and recipe_matches_slot(recipe, slot)
        and (not recipe["requiresAirfryer"] or answers.get("airfryer", False))
        and recipe_compatible(recipe, answers)
    ]
