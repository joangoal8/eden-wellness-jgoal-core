"""Wellness profiles, consents, and user timezone and locale.

Only creates and alters eden_ tables. The database is shared with Goalytics.

Revision ID: e002_wellness_profile_consents
Revises: e001_eden_baseline
Create Date: 2026-11-24
"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql
import sqlmodel

revision: str = "e002_wellness_profile_consents"
down_revision: Union[str, None] = "e001_eden_baseline"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

EDEN_TABLES = ("eden_wellness_profiles", "eden_consents")


def upgrade() -> None:
    op.add_column("eden_user_profiles", sa.Column("timezone", sqlmodel.sql.sqltypes.AutoString(), nullable=True))
    op.add_column("eden_user_profiles", sa.Column("locale", sqlmodel.sql.sqltypes.AutoString(), nullable=True))

    op.create_table(
        "eden_wellness_profiles",
        sa.Column("uid", sqlmodel.sql.sqltypes.AutoString(), nullable=False),
        sa.Column("schema_version", sa.Integer(), nullable=False),
        sa.Column("answers", postgresql.JSONB(astext_type=sa.Text()), nullable=False),
        sa.Column("created_at", sa.DateTime(), nullable=False),
        sa.Column("updated_at", sa.DateTime(), nullable=False),
        sa.ForeignKeyConstraint(["uid"], ["eden_user_profiles.uid"]),
        sa.PrimaryKeyConstraint("uid"),
    )

    op.create_table(
        "eden_consents",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("user_id", sqlmodel.sql.sqltypes.AutoString(), nullable=False),
        sa.Column("consent_type", sqlmodel.sql.sqltypes.AutoString(), nullable=False),
        sa.Column("version", sqlmodel.sql.sqltypes.AutoString(), nullable=False),
        sa.Column("granted", sa.Boolean(), nullable=False),
        sa.Column("created_at", sa.DateTime(), nullable=False),
        sa.ForeignKeyConstraint(["user_id"], ["eden_user_profiles.uid"]),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(op.f("ix_eden_consents_user_id"), "eden_consents", ["user_id"], unique=False)

    # Only the backend reads these tables: no public Supabase Data API access.
    for table in EDEN_TABLES:
        op.execute(f"ALTER TABLE {table} ENABLE ROW LEVEL SECURITY")


def downgrade() -> None:
    op.drop_index(op.f("ix_eden_consents_user_id"), table_name="eden_consents")
    op.drop_table("eden_consents")
    op.drop_table("eden_wellness_profiles")
    op.drop_column("eden_user_profiles", "locale")
    op.drop_column("eden_user_profiles", "timezone")
