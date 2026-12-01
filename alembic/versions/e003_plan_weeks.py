"""Weekly plans.

Only creates eden_ tables. The database is shared with Goalytics.

Revision ID: e003_plan_weeks
Revises: e002_wellness_profile_consents
Create Date: 2026-11-26
"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql
import sqlmodel

revision: str = "e003_plan_weeks"
down_revision: Union[str, None] = "e002_wellness_profile_consents"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

EDEN_TABLES = ("eden_plan_weeks",)


def upgrade() -> None:
    op.create_table(
        "eden_plan_weeks",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("user_id", sqlmodel.sql.sqltypes.AutoString(), nullable=False),
        sa.Column("week_start", sa.Date(), nullable=False),
        sa.Column("engine_version", sa.Integer(), nullable=False),
        sa.Column("light_days", postgresql.JSONB(astext_type=sa.Text()), nullable=False),
        sa.Column("meal_choices", postgresql.JSONB(astext_type=sa.Text()), nullable=False),
        sa.Column("meal_portions", postgresql.JSONB(astext_type=sa.Text()), nullable=False),
        sa.Column("schedule_overrides", postgresql.JSONB(astext_type=sa.Text()), nullable=False),
        sa.Column("days", postgresql.JSONB(astext_type=sa.Text()), nullable=False),
        sa.Column("generated_at", sa.DateTime(), nullable=False),
        sa.Column("created_at", sa.DateTime(), nullable=False),
        sa.Column("updated_at", sa.DateTime(), nullable=False),
        sa.ForeignKeyConstraint(["user_id"], ["eden_user_profiles.uid"]),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("user_id", "week_start", name="uq_eden_plan_weeks_user_week"),
    )
    op.create_index(op.f("ix_eden_plan_weeks_user_id"), "eden_plan_weeks", ["user_id"], unique=False)

    # Only the backend reads these tables: no public Supabase Data API access.
    for table in EDEN_TABLES:
        op.execute(f"ALTER TABLE {table} ENABLE ROW LEVEL SECURITY")


def downgrade() -> None:
    op.drop_index(op.f("ix_eden_plan_weeks_user_id"), table_name="eden_plan_weeks")
    op.drop_table("eden_plan_weeks")
