"""Add showdown_accounts table and remove showdown_username from user_profiles

Revision ID: 002
Revises: 001
Create Date: 2026-01-04

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

# revision identifiers, used by Alembic.
revision: str = '002'
down_revision: Union[str, None] = '001'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    # Create showdown_accounts table
    op.create_table(
        'showdown_accounts',
        sa.Column('id', postgresql.UUID(), nullable=False),
        sa.Column('user_id', sa.String(length=128), nullable=False),
        sa.Column('username', sa.String(length=100), nullable=False),
        sa.Column('display_name', sa.String(length=100), nullable=True),
        sa.Column('is_primary', sa.Boolean(), nullable=False, default=False),
        sa.Column('is_active', sa.Boolean(), nullable=False, default=True),
        sa.Column('added_at', sa.DateTime(), nullable=True),
        sa.PrimaryKeyConstraint('id'),
    )
    op.create_index('idx_showdown_user', 'showdown_accounts', ['user_id'])
    op.create_index('idx_showdown_username', 'showdown_accounts', ['username'])
    
    # Migrate existing showdown_username data to showdown_accounts
    # This preserves any existing data
    op.execute("""
        INSERT INTO showdown_accounts (id, user_id, username, is_primary, is_active, added_at)
        SELECT 
            gen_random_uuid(),
            uid,
            showdown_username,
            true,
            true,
            created_at
        FROM user_profiles
        WHERE showdown_username IS NOT NULL
    """)
    
    # Remove showdown_username column from user_profiles
    op.drop_index('idx_profiles_showdown', table_name='user_profiles')
    op.drop_column('user_profiles', 'showdown_username')


def downgrade() -> None:
    # Add showdown_username back to user_profiles
    op.add_column('user_profiles', sa.Column('showdown_username', sa.String(100), nullable=True))
    op.create_index('idx_profiles_showdown', 'user_profiles', ['showdown_username'])
    
    # Migrate primary showdown accounts back
    op.execute("""
        UPDATE user_profiles
        SET showdown_username = sa.username
        FROM showdown_accounts sa
        WHERE user_profiles.uid = sa.user_id AND sa.is_primary = true
    """)
    
    # Drop showdown_accounts table
    op.drop_table('showdown_accounts')
