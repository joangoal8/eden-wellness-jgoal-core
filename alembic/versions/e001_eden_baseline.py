"""Eden baseline: user profiles and coach conversations.

Only creates eden_ tables. The database is shared with Goalytics.

Revision ID: e001_eden_baseline
Revises:
Create Date: 2026-11-23
"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql
import sqlmodel

revision: str = "e001_eden_baseline"
down_revision: Union[str, None] = None
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

EDEN_TABLES = ("eden_user_profiles", "eden_conversations", "eden_chat_messages")


def upgrade() -> None:
    op.create_table(
        "eden_user_profiles",
        sa.Column("uid", sqlmodel.sql.sqltypes.AutoString(length=128), nullable=False),
        sa.Column("display_name", sqlmodel.sql.sqltypes.AutoString(length=100), nullable=True),
        sa.Column("region", sqlmodel.sql.sqltypes.AutoString(length=50), nullable=True),
        sa.Column("created_at", sa.DateTime(), nullable=False),
        sa.Column("updated_at", sa.DateTime(), nullable=False),
        sa.PrimaryKeyConstraint("uid"),
    )

    op.create_table(
        "eden_conversations",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("user_id", sqlmodel.sql.sqltypes.AutoString(), nullable=False),
        sa.Column("title", sqlmodel.sql.sqltypes.AutoString(), nullable=True),
        sa.Column("created_at", sa.DateTime(), nullable=False),
        sa.Column("updated_at", sa.DateTime(), nullable=False),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(op.f("ix_eden_conversations_user_id"), "eden_conversations", ["user_id"], unique=False)

    op.create_table(
        "eden_chat_messages",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("conversation_id", sa.Uuid(), nullable=False),
        sa.Column("role", sqlmodel.sql.sqltypes.AutoString(), nullable=False),
        sa.Column("content", sa.Text(), nullable=True),
        sa.Column("meta_data", postgresql.JSONB(astext_type=sa.Text()), nullable=True),
        sa.Column("created_at", sa.DateTime(), nullable=False),
        sa.ForeignKeyConstraint(["conversation_id"], ["eden_conversations.id"]),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(
        op.f("ix_eden_chat_messages_conversation_id"),
        "eden_chat_messages",
        ["conversation_id"],
        unique=False,
    )

    # Only the backend reads these tables: no public Supabase Data API access.
    for table in EDEN_TABLES:
        op.execute(f"ALTER TABLE {table} ENABLE ROW LEVEL SECURITY")


def downgrade() -> None:
    op.drop_index(op.f("ix_eden_chat_messages_conversation_id"), table_name="eden_chat_messages")
    op.drop_table("eden_chat_messages")
    op.drop_index(op.f("ix_eden_conversations_user_id"), table_name="eden_conversations")
    op.drop_table("eden_conversations")
    op.drop_table("eden_user_profiles")
