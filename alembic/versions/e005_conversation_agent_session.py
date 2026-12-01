"""The coach's Managed Agents session for each conversation.

Only alters eden_ tables. The database is shared with Goalytics.

Revision ID: e005_conversation_agent_session
Revises: e004_user_states
Create Date: 2026-11-30
"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa
import sqlmodel

revision: str = "e005_conversation_agent_session"
down_revision: Union[str, None] = "e004_user_states"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

# Creates no table
EDEN_TABLES: tuple[str, ...] = ()


def upgrade() -> None:
    op.add_column("eden_conversations", sa.Column("agent_session_id", sqlmodel.sql.sqltypes.AutoString(), nullable=True))
    # Already enabled by e001; idempotent, kept so every migration states it
    op.execute("ALTER TABLE eden_conversations ENABLE ROW LEVEL SECURITY")


def downgrade() -> None:
    op.drop_column("eden_conversations", "agent_session_id")
