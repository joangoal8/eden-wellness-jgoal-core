"""Add new columns to replays table for complete data

Revision ID: 003
Revises: 002
Create Date: 2026-01-04

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

# revision identifiers, used by Alembic.
revision: str = '003'
down_revision: Union[str, None] = '002'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    # Add new columns to replays table
    
    # P1 brought Pokemon
    op.add_column('replays', sa.Column('p1_brought', postgresql.ARRAY(sa.String()), nullable=True))
    
    # P2 brought Pokemon
    op.add_column('replays', sa.Column('p2_brought', postgresql.ARRAY(sa.String()), nullable=True))
    
    # Complete turn-by-turn logs
    op.add_column('replays', sa.Column('turn_logs', postgresql.JSONB(), nullable=True))
    
    # Rating changes
    op.add_column('replays', sa.Column('rating_change', postgresql.JSONB(), nullable=True))
    
    # Update analytics column to JSONB if not already
    # (it was dict, should be JSONB)
    
    # Add target column to battle_events
    op.add_column('battle_events', sa.Column('target', sa.String(100), nullable=True))
    
    # Remove raw_line column from battle_events (we have turn_logs now)
    op.drop_column('battle_events', 'raw_line')


def downgrade() -> None:
    # Add back raw_line
    op.add_column('battle_events', sa.Column('raw_line', sa.Text(), nullable=True))
    
    # Remove target
    op.drop_column('battle_events', 'target')
    
    # Remove new columns from replays
    op.drop_column('replays', 'rating_change')
    op.drop_column('replays', 'turn_logs')
    op.drop_column('replays', 'p2_brought')
    op.drop_column('replays', 'p1_brought')
