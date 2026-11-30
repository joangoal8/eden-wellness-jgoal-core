"""The state document the app syncs.

Only creates eden_ tables. The database is shared with Goalytics.

Revision ID: e004_user_states
Revises: e003_plan_weeks
Create Date: 2026-11-29
"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql
import sqlmodel

revision: str = "e004_user_states"
down_revision: Union[str, None] = "e003_plan_weeks"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

EDEN_TABLES = ("eden_user_states",)


def upgrade() -> None:
    op.create_table(
        "eden_user_states",
        sa.Column("uid", sqlmodel.sql.sqltypes.AutoString(), nullable=False),
        sa.Column("state", postgresql.JSONB(astext_type=sa.Text()), nullable=False),
        sa.Column("updated_at", sa.DateTime(), nullable=False),
        sa.Column("stored_at", sa.DateTime(), nullable=False),
        sa.ForeignKeyConstraint(["uid"], ["eden_user_profiles.uid"]),
        sa.PrimaryKeyConstraint("uid"),
    )

    # Only the backend reads these tables: no public Supabase Data API access.
    for table in EDEN_TABLES:
        op.execute(f"ALTER TABLE {table} ENABLE ROW LEVEL SECURITY")


def downgrade() -> None:
    op.drop_table("eden_user_states")
