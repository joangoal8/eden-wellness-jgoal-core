"""Add benchmark_team_slots table and update benchmark_teams

Revision ID: 2c3d4e5f6g7h
Revises: 1b2c3d4e5f6g
Create Date: 2026-01-15 23:15:00.000000

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

# revision identifiers, used by Alembic.
revision: str = '2c3d4e5f6g7h'
down_revision: Union[str, None] = '1b2c3d4e5f6g'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    # Create benchmark_team_slots table
    op.create_table(
        'benchmark_team_slots',
        sa.Column('id', postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column('benchmark_team_id', postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column('slot_index', sa.Integer(), nullable=False),
        
        # Pokedex FKs
        sa.Column('pokemon_id', sa.Integer(), nullable=False),
        sa.Column('item_id', sa.Integer(), nullable=True),
        sa.Column('ability_id', sa.Integer(), nullable=True),
        sa.Column('tera_type_id', sa.Integer(), nullable=True),
        
        # Moves
        sa.Column('move1_id', sa.Integer(), nullable=True),
        sa.Column('move2_id', sa.Integer(), nullable=True),
        sa.Column('move3_id', sa.Integer(), nullable=True),
        sa.Column('move4_id', sa.Integer(), nullable=True),
        
        # Stats
        sa.Column('nature', sa.String(20), nullable=True),
        sa.Column('evs', postgresql.JSONB(astext_type=sa.Text()), nullable=True, server_default='{}'),
        sa.Column('ivs', postgresql.JSONB(astext_type=sa.Text()), nullable=True, server_default='{}'),
        
        # Metadata
        sa.Column('shiny', sa.Boolean(), nullable=False, server_default='false'),
        sa.Column('gender', sa.String(10), nullable=True),
        sa.Column('level', sa.Integer(), nullable=False, server_default='50'),
        sa.Column('nickname', sa.String(50), nullable=True),
        
        # Keys
        sa.PrimaryKeyConstraint('id'),
        sa.ForeignKeyConstraint(['benchmark_team_id'], ['benchmark_teams.id'], ondelete='CASCADE'),
        sa.ForeignKeyConstraint(['pokemon_id'], ['pokemon.id']),
        sa.ForeignKeyConstraint(['item_id'], ['items.id']),
        sa.ForeignKeyConstraint(['ability_id'], ['abilities.id']),
        sa.ForeignKeyConstraint(['tera_type_id'], ['types.id']),
        sa.ForeignKeyConstraint(['move1_id'], ['moves.id']),
        sa.ForeignKeyConstraint(['move2_id'], ['moves.id']),
        sa.ForeignKeyConstraint(['move3_id'], ['moves.id']),
        sa.ForeignKeyConstraint(['move4_id'], ['moves.id']),
    )
    
    op.create_index('ix_benchmark_team_slots_benchmark_team_id', 'benchmark_team_slots', ['benchmark_team_id'])
    op.create_index('ix_benchmark_team_slots_pokemon_id', 'benchmark_team_slots', ['pokemon_id'])
    op.create_index('ix_benchmark_team_slots_item_id', 'benchmark_team_slots', ['item_id'])
    
    # Add is_parsed column to benchmark_teams
    op.add_column('benchmark_teams', sa.Column('is_parsed', sa.Boolean(), nullable=False, server_default='false'))
    
    # Remove deprecated columns (keep data for now, just mark as nullable)
    # We can drop them in a later migration after confirming slots work
    # op.drop_column('benchmark_teams', 'source_id')
    # op.drop_column('benchmark_teams', 'pokemon_names')
    # op.drop_column('benchmark_teams', 'pokemon_items')
    # op.drop_column('benchmark_teams', 'pokemon_details')


def downgrade() -> None:
    op.drop_column('benchmark_teams', 'is_parsed')
    op.drop_index('ix_benchmark_team_slots_item_id', table_name='benchmark_team_slots')
    op.drop_index('ix_benchmark_team_slots_pokemon_id', table_name='benchmark_team_slots')
    op.drop_index('ix_benchmark_team_slots_benchmark_team_id', table_name='benchmark_team_slots')
    op.drop_table('benchmark_team_slots')
