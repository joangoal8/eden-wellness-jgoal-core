"""
Async database connection using SQLAlchemy + asyncpg.
Configured for Supabase PostgreSQL.
"""
from collections.abc import AsyncGenerator
from functools import lru_cache

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine

from core.config import get_settings
# Import models to register them with SQLModel metadata
from core.models import user, chat, wellness, plan, state


def get_database_url() -> str:
    """Get database URL ensuring asyncpg driver is used."""
    settings = get_settings()
    url = settings.database_url
    
    # Ensure we use asyncpg driver
    if url.startswith("postgresql://"):
        url = url.replace("postgresql://", "postgresql+asyncpg://", 1)
    elif url.startswith("postgres://"):
        url = url.replace("postgres://", "postgresql+asyncpg://", 1)
    
    return url


@lru_cache
def get_engine():
    """Lazily create the async engine."""
    settings = get_settings()
    
    # Connect args for asyncpg with SSL (required for Supabase)
    connect_args = {
        "ssl": "require",  # Supabase requires SSL
    }
    
    return create_async_engine(
        get_database_url(),
        echo=settings.is_development,  # Log SQL in dev mode
        pool_size=5,
        max_overflow=10,
        pool_pre_ping=True,  # Verify connections are alive
        connect_args=connect_args,
    )


@lru_cache
def get_async_session_maker():
    """Get the async session maker."""
    return async_sessionmaker(
        get_engine(),
        class_=AsyncSession,
        expire_on_commit=False,
        autocommit=False,
        autoflush=False,
    )


async def check_db_connection() -> None:
    """Check connectivity. The database is shared, so schema changes only go through Alembic."""
    engine = get_engine()
    async with engine.connect() as conn:
        await conn.execute(text("SELECT 1"))


async def get_session() -> AsyncGenerator[AsyncSession, None]:
    """FastAPI dependency for database sessions."""
    async_session = get_async_session_maker()
    async with async_session() as session:
        try:
            yield session
            await session.commit()
        except Exception:
            await session.rollback()
            raise
        finally:
            await session.close()
