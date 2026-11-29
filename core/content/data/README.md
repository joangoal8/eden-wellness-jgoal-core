# Content catalog

The backend is the single source of Eden's content. The app (`@eden/content`) builds its
catalog from these files, so recipes and exercises use the app's shapes (camelCase).

| File | Origin | Edit |
|---|---|---|
| `recipes.json` | Prototype + `resources/recipes.allergens.json` | Generated: `scripts/import_prototype_content.py` |
| `exercises.json` | Prototype, with parsed steps | Generated |
| `workouts.json` | Prototype | Generated |
| `sources.json` | Prototype page text | Generated (backend only) |
| `allergens.json` | Allergen dataset taxonomy | Generated |
| `evidence.json` | Written by hand | By hand |
| `supplements.json` | Written by hand from NIH ODS, NCCIH, EFSA and ISSN; `draft` until reviewed by a pharmacist or dietitian | By hand |

Recipes and exercises carry a few backend-only fields the app ignores: `sourceId`, `page`,
`pages` and `allergenEvidence`.
