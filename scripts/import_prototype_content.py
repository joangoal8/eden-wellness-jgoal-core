"""
Import the content of the Eden HTML prototype into the catalog JSON files.

The backend is the single source of content: the app builds its catalog from these files,
so recipes and exercises use the app's shapes (CatalogRecipe and Exercise in @eden/content),
plus a few backend-only fields the app ignores (source page, allergen evidence).

Reads the prototype as data (its JavaScript is never executed) and writes:
- core/content/data/{recipes,exercises,workouts,sources,allergens}.json
- <media-dir>/<id>.webp and <media-dir>/thumbs/<id>.webp: images, to upload to storage

evidence.json and supplements.json are edited by hand and are not touched here.

Recipes take their allergens from resources/recipes.allergens.json (EU Regulation 1169/2011,
Annex II) and their diet from derive_diet(), which only ever downgrades the book's label.

Usage:
    python -I scripts/import_prototype_content.py PROTOTYPE.html --media-dir build/media
"""
import argparse
import base64
import json
import re
import unicodedata
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
DATA_DIR = ROOT / "core" / "content" / "data"
ALLERGENS_FILE = ROOT / "resources" / "recipes.allergens.json"

# The allergen dataset names the bowls book "bowl"
ALLERGEN_DOCUMENT_ALIASES = {"bowl": "bowls"}

# Annex II order: the allergen keys of @eden/domain
ALLERGEN_KEYS = [
    "gluten", "crustaceans", "eggs", "fish", "peanuts", "soy", "milk",
    "tree_nuts", "celery", "mustard", "sesame", "sulphites", "lupin", "molluscs",
]
# Product decision (2026-11-26): the allergen annotation is validated
ALLERGEN_STATUS = "reviewed"
RELATIONS = {"contains": "contains", "conditional": "conditional", "requires_verification": "toVerify"}

# Meat in title or ingredients. Plant-based burgers and meatballs are not meat.
MEAT = re.compile(
    r"\b(pollo|pavo|ternera|vacuno|buey|cerdo|jamon|bacon|beicon|panceta|torrezno|chorizo|salchich"
    r"|lomo|solomillo|cordero|carne|pechuga|muslo|contramuslo|chuleta|costilla|fiambre|salami"
    r"|pepperoni|mortadela|embutido|pato|conejo|chicken|beef|pork"
    r"|hamburguesas?\\b(?! (vegetal|vegana|de (garbanzos?|lentejas?|soja|tofu|alubias?|frijoles?|quinoa)))"
    r"|albondigas?\\b(?! (vegetal|vegana|de (garbanzos?|lentejas?|soja|tofu))))"
)

HONEY = re.compile(r"\bmiel\b")
SEAFOOD = {"fish", "crustaceans", "molluscs"}
ANIMAL_PRODUCTS = {"milk", "eggs"}
BOOK_DIETS = {"vegana": "vegan", "vegetariana": "vegetarian"}

# Exercise pages are PDF text with fixed Spanish labels. Some exercises describe two variants,
# each under "Descripción paso a paso (<variant>):".
EXERCISE_LABEL = re.compile(
    r"(Objetivo|Descripción paso a paso(?: \(([^)]+)\))?|Series y Repeticiones|Tiempo de Descanso"
    r"|Nivel de Dificultad|Variaciones/Progresiones|Fácil|Más Intensa):"
)

TOKEN = re.compile(r"""\s+|'(?:\\.|[^'\\])*'|"(?:\\.|[^"\\])*"|-?\d+(?:\.\d+)?|[A-Za-z_$][\w$]*|[{}\[\]:,]""")


def js_literal(source: str):
    """Parse a JavaScript object literal made of strings, numbers, arrays and objects."""
    tokens = []
    end = 0
    for match in TOKEN.finditer(source):
        if match.start() != end:
            raise ValueError(f"Unsupported syntax in JavaScript literal: {source[end:match.start() + 20]!r}")
        end = match.end()
        if not match.group().isspace():
            tokens.append(match.group())
    if end != len(source):
        raise ValueError("Unsupported syntax at the end of JavaScript literal")
    position = 0

    def parse():
        nonlocal position
        token = tokens[position]
        position += 1
        if token == "{":
            result = {}
            while tokens[position] != "}":
                key = tokens[position]
                key = parse_string(key) if key[0] in "'\"" else key
                assert tokens[position + 1] == ":", f"Expected ':' after {key}"
                position += 2
                result[key] = parse()
                if tokens[position] == ",":
                    position += 1
            position += 1
            return result
        if token == "[":
            result = []
            while tokens[position] != "]":
                result.append(parse())
                if tokens[position] == ",":
                    position += 1
            position += 1
            return result
        if token[0] in "'\"":
            return parse_string(token)
        if token in ("true", "false", "null"):
            return {"true": True, "false": False, "null": None}[token]
        if re.fullmatch(r"-?\d+(?:\.\d+)?", token):
            return float(token) if "." in token else int(token)
        raise ValueError(f"Unsupported token: {token}")

    value = parse()
    assert position == len(tokens), "Trailing tokens in JavaScript literal"
    return value


def parse_string(token: str) -> str:
    body = token[1:-1].replace('\\"', '"').replace("\\'", "'")
    return json.loads('"' + body.replace('"', '\\"') + '"') if "\\" in body else body


def constant(html: str, name: str) -> str:
    """Source text of the object literal assigned by `const NAME=`, up to its matching brace."""
    marker = f"const {name}="
    start = html.index(marker) + len(marker)
    depth = 0
    for match in TOKEN.finditer(html, start):
        token = match.group()
        if token in "{[":
            depth += 1
        elif token in "}]":
            depth -= 1
            if depth == 0:
                return html[start:match.end()]
    raise ValueError(f"Unterminated constant: {name}")


def fold(text: str) -> str:
    return "".join(c for c in unicodedata.normalize("NFD", text) if unicodedata.category(c) != "Mn").lower()


def derive_diet(source_label: str, title: str, ingredients: list[str], contains: list[str]) -> str:
    """
    The most restrictive diet a recipe satisfies. The book's label is only ever downgraded: fish and
    animal products come from the allergen annotation, so a "vegana" recipe that contains milk is vegetarian.
    """
    text = fold(" \n ".join([title, *ingredients]))
    if MEAT.search(text):
        return "varied"
    labelled = BOOK_DIETS.get(source_label)
    if not labelled or SEAFOOD & set(contains):
        return "pescetarian"
    if labelled == "vegetarian" or HONEY.search(text) or ANIMAL_PRODUCTS & set(contains):
        return "vegetarian"
    return "vegan"


def _clean(text: str) -> str | None:
    return re.sub(r"\s+([.,;:])", r"\1", text.strip()) or None


def _steps(text: str) -> list[str]:
    """Splits "1. Do this. 2. Then that." into steps; "1.5" or "90." mid-sentence do not split."""
    return [step for step in (_clean(s) for s in re.split(r"(?:^|\s)\d{1,2}\.\s+", text)) if step]


def parse_exercise_text(exercise_id: str, text: str) -> dict:
    """Objective, step-by-step methods, level and variations from an exercise page."""
    flat = re.sub(r"\s+", " ", text)
    labels = list(EXERCISE_LABEL.finditer(flat))
    sections = [
        {
            "label": "steps" if m.group(1).startswith("Descripción") else m.group(1),
            "variant": m.group(2),
            "body": flat[m.end():labels[i + 1].start() if i + 1 < len(labels) else len(flat)],
        }
        for i, m in enumerate(labels)
    ]

    def field(label: str) -> str | None:
        return _clean(next((s["body"] for s in sections if s["label"] == label), ""))

    level = field("Nivel de Dificultad")
    parsed = {
        "objective": field("Objetivo"),
        "methods": [{"variant": s["variant"], "steps": _steps(s["body"])} for s in sections if s["label"] == "steps"],
        "level": re.sub(r"\.$", "", level) if level else None,
        "easier": field("Fácil"),
        "harder": field("Más Intensa"),
    }
    if not parsed["objective"] or not parsed["methods"] or any(len(m["steps"]) < 2 for m in parsed["methods"]):
        raise ValueError(f"Exercise {exercise_id}: could not read objective and steps")
    return parsed


def number(value):
    """Integral floats as integers, as JSON.stringify writes them."""
    return int(value) if isinstance(value, float) and value.is_integer() else value


def allergen_annotations() -> tuple[list[dict], dict[tuple[str, int], dict]]:
    """Allergen taxonomy, and annotations keyed by (source_id, page)."""
    dataset = json.loads(ALLERGENS_FILE.read_text(encoding="utf-8"))
    keys = {a["code"]: ALLERGEN_KEYS[a["annex_ii_number"] - 1] for a in dataset["allergen_taxonomy"]}
    annotations = {}
    for recipe in dataset["recipes"]:
        if recipe["duplicate_of"]:
            continue
        allergens = recipe["allergens"]
        document = recipe["source"]["document_id"]
        annotations[(ALLERGEN_DOCUMENT_ALIASES.get(document, document), recipe["source"]["pdf_page"])] = {
            "id": recipe["id"],
            "title": recipe["title"].strip(),
            "contains": [keys[c] for c in allergens["contains"]],
            "conditional": [keys[c] for c in allergens["conditional"]],
            "toVerify": [keys[c] for c in allergens["requires_verification"]],
            "evidence": [
                {"allergen": keys[e["allergen_code"]], "relation": RELATIONS[e["relation"]], "trigger": e["trigger"]}
                for e in allergens["evidence"]
            ],
        }
    taxonomy = [
        {
            "key": keys[a["code"]],
            "annexIINumber": a["annex_ii_number"],
            "labelEs": a["label_es"],
            "labelEn": a["label_en"],
            "datasetCode": a["code"],
        }
        for a in dataset["allergen_taxonomy"]
    ]
    return taxonomy, annotations


def recipe_title(title: str, annotated: str) -> str:
    """Repair titles that are empty or truncated in the prototype."""
    title = title.strip()
    return annotated if not title or (annotated.startswith(title) and len(annotated) > len(title)) else title


def to_recipe(raw: dict, annotation: dict) -> dict:
    title = recipe_title(raw["title"], annotation["title"])
    return {
        "id": raw["id"],
        "title": title,
        "category": raw["category"],
        "diet": derive_diet(raw["diet"], title, raw["ingredients"], annotation["contains"]),
        "allergens": {k: annotation[k] for k in ("contains", "conditional", "toVerify")},
        "allergenStatus": ALLERGEN_STATUS,
        "allergenAnnotationId": annotation["id"],
        "requiresAirfryer": raw["source"] == "airfryer",
        "autoEligible": raw["autoEligible"] is True and raw["diet"] != "review",
        "activeMinutes": raw["operationalMinutes"],
        "publishedMinutes": raw.get("minutes"),
        "requiresAdvancePrep": raw.get("passive") is True,
        "nutrition": {
            key: [number(v) for v in raw["nutrition"][key][:2]] if isinstance(raw["nutrition"].get(key), list) else None
            for key in ("kcal", "protein", "fat", "carbs")
        },
        "servingBasis": raw.get("nutritionUnit"),
        "ingredients": raw["ingredients"],
        "steps": raw["steps"],
        "imageIds": raw["imageIds"],
        "warnings": raw.get("warnings") or [],
        "sourceDietLabel": raw["diet"],
        # Backend only
        "sourceId": raw["source"],
        "page": raw["page"],
        "pages": raw["pages"],
        "allergenEvidence": annotation["evidence"],
    }


def to_exercise(raw: dict) -> dict:
    return {
        "id": raw["id"],
        "title": raw["title"].strip(),
        "category": raw["category"],
        "series": raw.get("series") or None,
        "rest": raw.get("rest") or None,
        **parse_exercise_text(raw["id"], raw["text"]),
        "description": raw["text"],
        "imageIds": raw["imageIds"],
        # Backend only
        "sourceId": raw["source"],
        "page": raw["page"],
    }


def write_json(name: str, data) -> None:
    path = DATA_DIR / name
    path.write_text(json.dumps(data, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    print(f"{path.relative_to(DATA_DIR.parents[2])}: {path.stat().st_size // 1024} KB")


def write_images(images: dict[str, str], directory: Path) -> None:
    directory.mkdir(parents=True, exist_ok=True)
    for image_id, data_uri in images.items():
        if not re.fullmatch(r"[0-9a-f]{20}", image_id):
            raise ValueError(f"Unexpected image id: {image_id}")
        header, payload = data_uri.split(",", 1)
        if header != "data:image/webp;base64":
            raise ValueError(f"Unexpected image type for {image_id}: {header}")
        (directory / f"{image_id}.webp").write_bytes(base64.b64decode(payload))


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("prototype", type=Path)
    parser.add_argument("--media-dir", type=Path, required=True)
    args = parser.parse_args()

    html = args.prototype.read_text(encoding="utf-8")
    source_data = json.loads(constant(html, "SOURCE_DATA"))
    document_images = json.loads(constant(html, "DOCUMENT_IMAGES"))
    workout_rows = js_literal(constant(html, "WORKOUT_ROWS"))
    allergen_taxonomy, annotations = allergen_annotations()
    missing = [r["id"] for r in source_data["recipes"] if (r["source"], r["page"]) not in annotations]
    if missing:
        raise ValueError(f"Recipes without allergen annotations: {missing}")

    write_json("recipes.json", [to_recipe(r, annotations[(r["source"], r["page"])]) for r in source_data["recipes"]])
    write_json("exercises.json", [to_exercise(e) for e in source_data["exercises"]])
    write_json("workouts.json", {
        key: {
            equipment: [{"title": name, "prescription": series, "exerciseId": exercise_id} for name, series, exercise_id in rows]
            for equipment, rows in variants.items()
        }
        for key, variants in workout_rows.items()
    })
    write_json("sources.json", [
        {
            "id": d["id"],
            "filename": d["filename"],
            "title": d["title"],
            "kind": d["kind"],
            "pageCount": d["pageCount"],
            "pages": [
                {"text": text, "imageIds": document_images.get(d["id"], {}).get(str(number), [])}
                for number, text in enumerate(d["pages"], start=1)
            ],
        }
        for d in source_data["documents"]
    ])
    write_json("allergens.json", allergen_taxonomy)

    write_images(json.loads(constant(html, "IMAGE_ASSETS")), args.media_dir)
    write_images(json.loads(constant(html, "IMAGE_THUMBS")), args.media_dir / "thumbs")
    print(f"Images written to {args.media_dir}")


if __name__ == "__main__":
    main()
