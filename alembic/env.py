"""
Alembic environment configuration for sync SQLAlchemy with psycopg2.
"""
from logging.config import fileConfig

from alembic import context
from sqlalchemy import pool, create_engine
from sqlmodel import SQLModel

from core.config import get_settings
from core.models import UserProfile, Conversation, ChatMessage, WellnessProfile, Consent, PlanWeek  # Import all models

# Alembic Config object
config = context.config

# Interpret the config file for Python logging
if config.config_file_name is not None:
    fileConfig(config.config_file_name)

# SQLModel metadata for 'autogenerate'
target_metadata = SQLModel.metadata

# Get database URL from settings
settings = get_settings()

# The database is shared with Goalytics: Eden has its own version table
# and must never see, alter or drop anything outside the eden_ prefix.
EDEN_TABLE_PREFIX = "eden_"
EDEN_VERSION_TABLE = "eden_alembic_version"


def include_name(name, type_, parent_names) -> bool:
    """Exclude every reflected table that does not belong to Eden."""
    if type_ == "table":
        return name.startswith(EDEN_TABLE_PREFIX)
    return True


def get_sync_url() -> str:
    """Get database URL with sync psycopg2 driver for migrations."""
    url = settings.database_url
    
    # Convert to sync driver for Alembic
    if "postgresql+asyncpg" in url:
        url = url.replace("postgresql+asyncpg", "postgresql+psycopg2")
    elif url.startswith("postgresql://"):
        url = url.replace("postgresql://", "postgresql+psycopg2://", 1)
    elif url.startswith("postgres://"):
        url = url.replace("postgres://", "postgresql+psycopg2://", 1)
    
    return url


def run_migrations_offline() -> None:
    """Run migrations in 'offline' mode."""
    url = get_sync_url()
    context.configure(
        url=url,
        target_metadata=target_metadata,
        version_table=EDEN_VERSION_TABLE,
        include_name=include_name,
        literal_binds=True,
        dialect_opts={"paramstyle": "named"},
    )

    with context.begin_transaction():
        context.run_migrations()


def run_migrations_online() -> None:
    """Run migrations in 'online' mode."""
    connectable = create_engine(
        get_sync_url(),
        poolclass=pool.NullPool,
        connect_args={"sslmode": "require"},  # Required for Supabase
    )

    with connectable.connect() as connection:
        context.configure(
            connection=connection,
            target_metadata=target_metadata,
            version_table=EDEN_VERSION_TABLE,
            include_name=include_name,
        )

        with context.begin_transaction():
            context.run_migrations()


if context.is_offline_mode():
    run_migrations_offline()
else:
    run_migrations_online()
