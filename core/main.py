"""
Eden Backend - FastAPI Application
A personal wellness assistant with daily plans, nutrition and coaching.
"""
import os
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI
from fastapi.staticfiles import StaticFiles
from fastapi.middleware.cors import CORSMiddleware

from core.config import get_settings
from core.database import check_db_connection
from core.routers import ai_agents_coach_router, auth_router, coach_router, me_router, wellness_router, account_router, content_router, plans_router

settings = get_settings()


@asynccontextmanager
async def lifespan(app: FastAPI):
    """Application lifespan events."""
    # Startup: Check the database in development
    if settings.is_development:
        try:
            await check_db_connection()
            print("✅ Database connected successfully")
        except Exception as e:
            print(f"⚠️  Database connection failed: {e}")
            print("   Configure DATABASE_URL in .env file to enable database features")

    # The coach's Managed Agent must exist and carry every tool its registry declares; never stops the boot
    if settings.eden_coach_agent_id:
        from core.coach.managed_agent.agent_registry import ensure
        await ensure(settings.eden_coach_agent_id)
    
    yield
    
    # Shutdown: Clean up resources if needed


app = FastAPI(
    title="Eden API",
    description="Personal wellness assistant API",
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
app.include_router(me_router)
app.include_router(coach_router)
app.include_router(ai_agents_coach_router)
app.include_router(wellness_router)
app.include_router(account_router)
app.include_router(content_router)
app.include_router(plans_router)

# Development only: serve content images locally. In production they come from storage
if settings.media_dir and Path(settings.media_dir).is_dir():
    app.mount("/media", StaticFiles(directory=settings.media_dir), name="media")


@app.get("/health", tags=["health"])
async def health_check():
    """Health check endpoint."""
    return {"status": "ok", "version": "1.0.0"}


@app.get("/", tags=["health"])
async def root():
    """Root endpoint with API info."""
    return {
        "name": "Eden API",
        "version": "1.0.0",
        "docs": "/docs",
    }
