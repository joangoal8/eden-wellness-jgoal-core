"""Add subscription_offers table

Revision ID: 0a1b2c3d4e5f
Revises: 9b2c3d4e5f6g
Create Date: 2026-01-14 20:00:00.000000

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

# revision identifiers, used by Alembic.
revision: str = '0a1b2c3d4e5f'
down_revision: Union[str, None] = '9b2c3d4e5f6g'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table(
        'subscription_offers',
        sa.Column('id', postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column('name', sa.String(100), nullable=False),
        sa.Column('description', sa.String(500), nullable=True),
        sa.Column('stripe_product_id', sa.String(100), nullable=False),
        sa.Column('stripe_price_id', sa.String(100), nullable=False),
        sa.Column('price_amount', sa.Integer(), nullable=False, server_default='0'),
        sa.Column('price_currency', sa.String(3), nullable=False, server_default='usd'),
        sa.Column('billing_period', sa.String(20), nullable=False, server_default='month'),
        sa.Column('trial_days', sa.Integer(), nullable=False, server_default='7'),
        sa.Column('is_active', sa.Boolean(), nullable=False, server_default='true'),
        sa.Column('is_featured', sa.Boolean(), nullable=False, server_default='false'),
        sa.Column('sort_order', sa.Integer(), nullable=False, server_default='0'),
        sa.Column('created_at', sa.DateTime(), nullable=False, server_default=sa.text('CURRENT_TIMESTAMP')),
        sa.Column('updated_at', sa.DateTime(), nullable=False, server_default=sa.text('CURRENT_TIMESTAMP')),
        sa.PrimaryKeyConstraint('id')
    )
    
    # Indexes
    op.create_index('ix_subscription_offers_stripe_product_id', 'subscription_offers', ['stripe_product_id'])
    op.create_index('ix_subscription_offers_stripe_price_id', 'subscription_offers', ['stripe_price_id'], unique=True)


def downgrade() -> None:
    op.drop_index('ix_subscription_offers_stripe_price_id', table_name='subscription_offers')
    op.drop_index('ix_subscription_offers_stripe_product_id', table_name='subscription_offers')
    op.drop_table('subscription_offers')
