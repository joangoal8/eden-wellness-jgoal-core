"""Initial database schema with Firebase Auth

Revision ID: 001
Revises: 
Create Date: 2026-01-04

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

# revision identifiers, used by Alembic.
revision: str = '001'
down_revision: Union[str, None] = None
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    # User Profiles table (extends Firebase Auth)
    op.create_table(
        'user_profiles',
        sa.Column('uid', sa.String(length=128), nullable=False),  # Firebase UID
        sa.Column('display_name', sa.String(length=100), nullable=True),
        sa.Column('showdown_username', sa.String(length=100), nullable=True),
        sa.Column('region', sa.String(length=50), nullable=True),
        sa.Column('created_at', sa.DateTime(), nullable=True),
        sa.Column('updated_at', sa.DateTime(), nullable=True),
        sa.PrimaryKeyConstraint('uid'),
    )
    op.create_index('idx_profiles_showdown', 'user_profiles', ['showdown_username'])
    
    # Teams table
    op.create_table(
        'teams',
        sa.Column('id', postgresql.UUID(), nullable=False),
        sa.Column('user_id', sa.String(length=128), nullable=False),  # Firebase UID
        sa.Column('name', sa.String(length=200), nullable=False),
        sa.Column('format', sa.String(length=100), nullable=False),
        sa.Column('slots', postgresql.JSONB(), nullable=True),
        sa.Column('tags', postgresql.ARRAY(sa.String()), nullable=True),
        sa.Column('created_at', sa.DateTime(), nullable=True),
        sa.Column('updated_at', sa.DateTime(), nullable=True),
        sa.PrimaryKeyConstraint('id'),
    )
    op.create_index('idx_teams_user', 'teams', ['user_id'])
    op.create_index('idx_teams_format', 'teams', ['format'])
    
    # Replays table
    op.create_table(
        'replays',
        sa.Column('id', postgresql.UUID(), nullable=False),
        sa.Column('user_id', sa.String(length=128), nullable=True),  # Firebase UID (nullable for anon)
        sa.Column('showdown_id', sa.String(length=100), nullable=False),
        sa.Column('url', sa.Text(), nullable=False),
        sa.Column('format', sa.String(length=100), nullable=False),
        sa.Column('p1_name', sa.String(length=100), nullable=False),
        sa.Column('p1_team', postgresql.JSONB(), nullable=True),
        sa.Column('p1_leads', postgresql.ARRAY(sa.String()), nullable=True),
        sa.Column('p2_name', sa.String(length=100), nullable=False),
        sa.Column('p2_team', postgresql.JSONB(), nullable=True),
        sa.Column('p2_leads', postgresql.ARRAY(sa.String()), nullable=True),
        sa.Column('winner', sa.String(length=10), nullable=True),
        sa.Column('turns', sa.Integer(), nullable=False),
        sa.Column('tags', postgresql.ARRAY(sa.String()), nullable=True),
        sa.Column('notes', sa.Text(), nullable=True),
        sa.Column('uploaded_at', sa.DateTime(), nullable=False),
        sa.Column('created_at', sa.DateTime(), nullable=True),
        sa.PrimaryKeyConstraint('id'),
    )
    op.create_index('idx_replays_user', 'replays', ['user_id'])
    op.create_index('idx_replays_showdown_id', 'replays', ['showdown_id'], unique=True)
    op.create_index('idx_replays_format', 'replays', ['format'])
    op.create_index('idx_replays_winner', 'replays', ['winner'])
    
    # Battle Events table
    op.create_table(
        'battle_events',
        sa.Column('id', postgresql.UUID(), nullable=False),
        sa.Column('replay_id', postgresql.UUID(), nullable=False),
        sa.Column('turn', sa.Integer(), nullable=False),
        sa.Column('event_type', sa.String(length=50), nullable=False),
        sa.Column('player', sa.String(length=10), nullable=False),
        sa.Column('pokemon', sa.String(length=100), nullable=True),
        sa.Column('details', postgresql.JSONB(), nullable=True),
        sa.Column('raw_line', sa.Text(), nullable=True),
        sa.ForeignKeyConstraint(['replay_id'], ['replays.id'], ondelete='CASCADE'),
        sa.PrimaryKeyConstraint('id'),
    )
    op.create_index('idx_events_replay', 'battle_events', ['replay_id'])
    op.create_index('idx_events_turn', 'battle_events', ['turn'])
    op.create_index('idx_events_type', 'battle_events', ['event_type'])


def downgrade() -> None:
    op.drop_table('battle_events')
    op.drop_table('replays')
    op.drop_table('teams')
    op.drop_table('user_profiles')
