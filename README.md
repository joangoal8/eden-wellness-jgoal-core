# Eden Backend

FastAPI backend for Eden, a personal wellness assistant for iOS and Android.

## Stack

- FastAPI, SQLModel and Alembic on Supabase PostgreSQL
- Firebase Authentication (project `goalitycs-app`)
- LangGraph coach with SSE streaming

## Quick start

```bash
python -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
cp .env.example .env
uvicorn core.main:app --reload --port 8080
```

## Shared database

Eden shares its database with Goalytics. To keep both apps safe:

- Every Eden table uses the `eden_` prefix.
- Eden migrations are tracked in `eden_alembic_version` and ignore all other tables.
- Every new table must enable Row Level Security in its migration.
- The app never creates tables on startup. Schema changes only go through Alembic.

Always review the SQL before applying a migration:

```bash
alembic upgrade head --sql
```

## Tests

```bash
pytest
```
