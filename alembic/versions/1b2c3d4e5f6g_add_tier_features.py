"""Add tier and features columns

Revision ID: 1b2c3d4e5f6g
Revises: 0a1b2c3d4e5f
Create Date: 2026-01-15 08:00:00.000000

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

# revision identifiers, used by Alembic.
revision: str = '1b2c3d4e5f6g'
down_revision: Union[str, None] = '0a1b2c3d4e5f'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    # Add columns to subscription_offers
    op.add_column('subscription_offers', sa.Column('tier', sa.String(50), nullable=False, server_default='pro'))
    op.add_column('subscription_offers', sa.Column('tagline', sa.String(100), nullable=True))
    op.add_column('subscription_offers', sa.Column('features', postgresql.JSONB(astext_type=sa.Text()), nullable=True, server_default='[]'))
    op.add_column('subscription_offers', sa.Column('limits', postgresql.JSONB(astext_type=sa.Text()), nullable=True, server_default='{}'))
    
    op.create_index('ix_subscription_offers_tier', 'subscription_offers', ['tier'])
    
    # Add subscription_tier to user_profiles
    op.add_column('user_profiles', sa.Column('subscription_tier', sa.String(50), nullable=False, server_default='none'))


def downgrade() -> None:
    op.drop_column('user_profiles', 'subscription_tier')
    op.drop_index('ix_subscription_offers_tier', table_name='subscription_offers')
    op.drop_column('subscription_offers', 'limits')
    op.drop_column('subscription_offers', 'features')
    op.drop_column('subscription_offers', 'tagline')
    op.drop_column('subscription_offers', 'tier')
