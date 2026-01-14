"""Add subscription fields to user_profiles

Revision ID: 9b2c3d4e5f6g
Revises: 8a1b2c3d4e5f
Create Date: 2026-01-13 22:30:00.000000

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa

# revision identifiers, used by Alembic.
revision: str = '9b2c3d4e5f6g'
down_revision: Union[str, None] = '8a1b2c3d4e5f'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    # Add Stripe subscription columns to user_profiles
    op.add_column('user_profiles', sa.Column('stripe_customer_id', sa.String(100), nullable=True))
    op.add_column('user_profiles', sa.Column('subscription_id', sa.String(100), nullable=True))
    op.add_column('user_profiles', sa.Column('subscription_status', sa.String(20), nullable=False, server_default='none'))
    op.add_column('user_profiles', sa.Column('trial_ends_at', sa.DateTime(), nullable=True))
    op.add_column('user_profiles', sa.Column('current_period_end', sa.DateTime(), nullable=True))
    
    # Create index for stripe_customer_id (for webhook lookups)
    op.create_index('ix_user_profiles_stripe_customer_id', 'user_profiles', ['stripe_customer_id'])


def downgrade() -> None:
    op.drop_index('ix_user_profiles_stripe_customer_id', table_name='user_profiles')
    op.drop_column('user_profiles', 'current_period_end')
    op.drop_column('user_profiles', 'trial_ends_at')
    op.drop_column('user_profiles', 'subscription_status')
    op.drop_column('user_profiles', 'subscription_id')
    op.drop_column('user_profiles', 'stripe_customer_id')
