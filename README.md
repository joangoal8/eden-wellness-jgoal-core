# Goalytics Backend

A production-grade FastAPI backend for Goalytics, a competitive esports analytics platform focusing on Pokémon VGC.

## Features

- 🎮 **Replay Parsing** - Fetch and parse Pokémon Showdown replays
- 📊 **Analytics Engine** - Win rates, lead patterns, matchup analysis
- 🤖 **AI Insights** - LLM-powered analysis via SSE streaming (OpenAI, Gemini, Claude)
- 🔐 **JWT Authentication** - Secure multi-tenant data isolation
- 🐘 **Supabase PostgreSQL** - Reliable cloud database

## Quick Start

### 1. Prerequisites

- Python 3.11+
- PostgreSQL 15+ (or Supabase account)

### 2. Installation

```bash
cd goalitycs-core

# Create virtual environment
python -m venv venv
source venv/bin/activate  # On Windows: venv\Scripts\activate

# Install dependencies
pip install -r requirements.txt
```

### 3. Configuration

Copy the example environment file and configure:

```bash
cp .env.example .env
```

Edit `.env` with your credentials:

```env
# Supabase PostgreSQL
DATABASE_URL=postgresql+asyncpg://postgres:YOUR-PASSWORD@db.YOUR-PROJECT.supabase.co:5432/postgres

# JWT (generate a secure key)
JWT_SECRET_KEY=your-super-secret-key

# AI Provider (choose one or more)
OPENAI_API_KEY=sk-...
GOOGLE_API_KEY=...
ANTHROPIC_API_KEY=sk-ant-...
DEFAULT_AI_PROVIDER=openai

# CORS
ALLOWED_ORIGINS=http://localhost:3000
```

### 4. Database Setup

Run migrations:

```bash
# For initial setup with Supabase, you may need psycopg2:
pip install psycopg2-binary

alembic upgrade head
```

### 5. Run Development Server

```bash
uvicorn core.main:app --reload
```

The API will be available at:
- **API**: http://localhost:8000
- **Docs**: http://localhost:8000/docs
- **ReDoc**: http://localhost:8000/redoc

## API Endpoints

### Authentication

| Method | Endpoint | Description |
|--------|----------|-------------|
| POST | `/api/auth/register` | Register new user |
| POST | `/api/auth/login` | Login, get JWT token |
| GET | `/api/auth/me` | Get current user profile |

### Replays

| Method | Endpoint | Description |
|--------|----------|-------------|
| POST | `/api/replays/parse` | Parse a Showdown replay URL |
| GET | `/api/replays` | List user's replays (paginated) |
| GET | `/api/replays/{id}` | Get specific replay |
| DELETE | `/api/replays/{id}` | Delete a replay |
| PATCH | `/api/replays/{id}/tags` | Update replay tags |

### Analytics

| Method | Endpoint | Description |
|--------|----------|-------------|
| GET | `/api/analytics/summary` | Aggregate stats (win rate, leads, etc.) |
| GET | `/api/analytics/matchups?pokemon=Pelipper` | Matchup analysis |

### AI (SSE Streaming)

| Method | Endpoint | Description |
|--------|----------|-------------|
| GET | `/api/ai/analyze-replay/{id}` | Stream replay analysis |
| POST | `/api/ai/team-analysis` | Stream team composition analysis |
| GET | `/api/ai/predict-leads?opponent_team=...` | Stream lead predictions |

## Project Structure

```
goalitycs-core/
├── core/
│   ├── main.py           # FastAPI app
│   ├── config.py         # Pydantic settings
│   ├── database.py       # Async database
│   ├── models/           # SQLModel models
│   ├── schemas/          # Pydantic DTOs
│   ├── services/         # Business logic
│   ├── routers/          # API endpoints
│   └── utils/            # Helpers
├── alembic/              # Migrations
├── requirements.txt
└── .env.example
```

## AI Provider Configuration

The backend supports multiple AI providers. Set `DEFAULT_AI_PROVIDER` or pass `?provider=` query parameter to endpoints:

- **OpenAI**: GPT-4 Turbo (default)
- **Gemini**: Google Gemini 1.5 Pro
- **Anthropic**: Claude 3.5 Sonnet

## Development

```bash
# Run with auto-reload
uvicorn core.main:app --reload --port 8000

# Create new migration
alembic revision --autogenerate -m "description"

# Apply migrations
alembic upgrade head
```

## License

MIT
