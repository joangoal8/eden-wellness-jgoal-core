"""
Test fixtures: in-memory SQLite and a fake Firebase user.

Tests never touch the shared database or Firebase.
"""
import pytest_asyncio
from httpx import ASGITransport, AsyncClient
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine
from sqlalchemy.pool import StaticPool
from sqlmodel import SQLModel

from core.database import get_session
from core.main import app
from core.utils.dependencies import get_current_user


@pytest_asyncio.fixture
async def session_maker():
    engine = create_async_engine(
        "sqlite+aiosqlite://",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    async with engine.begin() as conn:
        await conn.run_sync(SQLModel.metadata.create_all)
    yield async_sessionmaker(engine, expire_on_commit=False)
    await engine.dispose()


@pytest_asyncio.fixture
async def client(session_maker):
    """Client authenticated as user-1. Set client.uid to switch user."""
    async def override_session():
        async with session_maker() as session:
            yield session

    http = AsyncClient(transport=ASGITransport(app=app), base_url="http://test")
    http.uid = "user-1"

    async def override_user():
        return {"uid": http.uid, "email": f"{http.uid}@example.com", "email_verified": True}

    app.dependency_overrides[get_session] = override_session
    app.dependency_overrides[get_current_user] = override_user
    yield http
    await http.aclose()
    app.dependency_overrides.clear()
