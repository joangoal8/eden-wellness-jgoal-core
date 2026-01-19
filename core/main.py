"""
Goalytics Backend - FastAPI Application
A competitive esports analytics platform for Pokémon VGC.
"""
import os
from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from core.config import get_settings
from core.database import init_db
from core.routers import replays_router, analytics_router, ai_router, auth_router, showdown_accounts_router, teams_router, chat_router, pokedex_router, benchmarks_router, subscriptions_router, webhook_router, damage_router, meta_router, recommendations_router

settings = get_settings()


@asynccontextmanager
async def lifespan(app: FastAPI):
    """Application lifespan events."""
    # Startup: Initialize database tables in development
    if settings.is_development:
        try:
            await init_db()
            print("✅ Database connected successfully")
        except Exception as e:
            print(f"⚠️  Database connection failed: {e}")
            print("   Configure DATABASE_URL in .env file to enable database features")
    
    yield
    
    # Shutdown: Clean up resources if needed


app = FastAPI(
    title="Goalytics API",
    description="Competitive esports analytics platform for Pokémon VGC",
    version="1.0.0",
    lifespan=lifespan,
    docs_url="/docs",
    redoc_url="/redoc",
)

# Configure CORS
app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.cors_origins,
    allow_credentials=True,
    allow_methods=["GET", "POST", "PUT", "DELETE", "OPTIONS", "PATCH"],
    allow_headers=["*"],
)

# Register routers
app.include_router(auth_router)
app.include_router(showdown_accounts_router)
app.include_router(replays_router)
app.include_router(analytics_router)
app.include_router(ai_router)
app.include_router(teams_router)
app.include_router(chat_router)
app.include_router(pokedex_router)
app.include_router(benchmarks_router)
app.include_router(subscriptions_router)
app.include_router(webhook_router)
app.include_router(damage_router)
app.include_router(meta_router)
app.include_router(recommendations_router)


@app.get("/health", tags=["health"])
async def health_check():
    """Health check endpoint."""
    return {"status": "ok", "version": "1.0.0"}


@app.get("/", tags=["health"])
async def root():
    """Root endpoint with API info."""
    return {
        "name": "Goalytics API",
        "version": "1.0.0",
        "docs": "/docs",
    }
