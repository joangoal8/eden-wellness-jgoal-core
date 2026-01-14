"""Add benchmark_teams table

Revision ID: 8a1b2c3d4e5f
Revises: 6a9e148bd583
Create Date: 2026-01-13 14:00:00.000000

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

# revision identifiers, used by Alembic.
revision: str = '8a1b2c3d4e5f'
down_revision: Union[str, None] = '1aab84a49196'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table(
        'benchmark_teams',
        sa.Column('id', postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column('source_id', sa.String(50), nullable=False),
        sa.Column('source_name', sa.String(100), nullable=False, server_default='vgcpastes'),
        sa.Column('regulation', sa.String(10), nullable=False),
        sa.Column('format', sa.String(50), nullable=False, server_default='gen9vgc2025'),
        sa.Column('description', sa.Text(), nullable=False),
        sa.Column('author_name', sa.String(200), nullable=False),
        sa.Column('pokepaste_url', sa.Text(), nullable=True),
        sa.Column('tournament', sa.String(200), nullable=True),
        sa.Column('placement', sa.String(50), nullable=True),
        sa.Column('date_shared', sa.Date(), nullable=True),
        sa.Column('pokemon_names', postgresql.JSONB(astext_type=sa.Text()), nullable=True, server_default='[]'),
        sa.Column('pokemon_items', postgresql.JSONB(astext_type=sa.Text()), nullable=True, server_default='[]'),
        sa.Column('pokemon_details', postgresql.JSONB(astext_type=sa.Text()), nullable=True, server_default='[]'),
        sa.Column('has_ev_spreads', sa.Boolean(), nullable=False, server_default='false'),
        sa.Column('created_at', sa.DateTime(), nullable=False, server_default=sa.text('CURRENT_TIMESTAMP')),
        sa.Column('updated_at', sa.DateTime(), nullable=False, server_default=sa.text('CURRENT_TIMESTAMP')),
        sa.PrimaryKeyConstraint('id')
    )
    
    # Indexes
    op.create_index('ix_benchmark_teams_source_id', 'benchmark_teams', ['source_id'], unique=True)
    op.create_index('ix_benchmark_teams_regulation', 'benchmark_teams', ['regulation'])
    op.create_index('ix_benchmark_teams_date_shared', 'benchmark_teams', ['date_shared'])
    op.create_index('ix_benchmark_teams_regulation_date', 'benchmark_teams', ['regulation', 'date_shared'])


def downgrade() -> None:
    op.drop_index('ix_benchmark_teams_regulation_date', table_name='benchmark_teams')
    op.drop_index('ix_benchmark_teams_date_shared', table_name='benchmark_teams')
    op.drop_index('ix_benchmark_teams_regulation', table_name='benchmark_teams')
    op.drop_index('ix_benchmark_teams_source_id', table_name='benchmark_teams')
    op.drop_table('benchmark_teams')
