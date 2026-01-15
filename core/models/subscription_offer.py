"""
Subscription Offer model - Database-driven pricing with tiers and features.

Allows updating offers without redeploying.
Supports multiple tiers (Pro, Premium) with different feature sets.
"""
from datetime import datetime
from typing import Any
from uuid import UUID, uuid4

from sqlalchemy import Column
from sqlalchemy.dialects.postgresql import JSONB
from sqlmodel import SQLModel, Field


class SubscriptionOffer(SQLModel, table=True):
    """
    A subscription offer/plan available to users.
    
    Stored in database so pricing can be updated without deployment.
    Links to Stripe products/prices.
    
    Tier Examples:
    - "free": Limited features, no payment
    - "pro": Standard paid tier
    - "premium": Full feature access
    - "enterprise": Custom limits, priority support
    """
    __tablename__ = "subscription_offers"
    
    id: UUID = Field(default_factory=uuid4, primary_key=True)
    
    # Tier identification
    tier: str = Field(default="pro", max_length=50, index=True)  # free, pro, premium, enterprise
    
    # Display info
    name: str = Field(max_length=100)  # "Pro Monthly", "Premium Annual"
    description: str | None = Field(default=None, max_length=500)
    tagline: str | None = Field(default=None, max_length=100)  # "Most Popular", "Best Value"
    
    # Stripe IDs
    stripe_product_id: str = Field(max_length=100, index=True)  # prod_xxx
    stripe_price_id: str = Field(max_length=100, unique=True)   # price_xxx
    
    # Pricing display (for frontend, actual charge is from Stripe)
    price_amount: int = Field(default=0)  # Amount in cents (e.g., 999 = $9.99)
    price_currency: str = Field(default="usd", max_length=3)
    billing_period: str = Field(default="month", max_length=20)  # "month", "year"
    
    # Trial
    trial_days: int = Field(default=7)
    
    # Features included in this tier (for display and backend checks)
    features: list[str] = Field(default=[], sa_column=Column(JSONB))
    # Example: ["unlimited_replays", "ai_insights", "team_builder", "lead_analytics"]
    
    # Usage limits for this tier
    limits: dict[str, Any] = Field(default={}, sa_column=Column(JSONB))
    # Example: {"replays_per_month": 100, "teams": 5, "ai_queries_per_day": 50}
    
    # Offer status
    is_active: bool = Field(default=True)
    is_featured: bool = Field(default=False)  # Highlight in UI
    sort_order: int = Field(default=0)  # Display order
    
    # Metadata
    created_at: datetime = Field(default_factory=datetime.utcnow)
    updated_at: datetime = Field(default_factory=datetime.utcnow)
    
    @property
    def price_display(self) -> str:
        """Format price for display (e.g., '$9.99/month')."""
        if self.price_amount == 0:
            return "Free"
        amount = self.price_amount / 100
        symbol = "€" if self.price_currency.lower() == "eur" else "$"
        return f"{symbol}{amount:.2f}/{self.billing_period}"
    
    def has_feature(self, feature: str) -> bool:
        """Check if this tier includes a specific feature."""
        return feature in (self.features or [])
    
    def get_limit(self, limit_name: str, default: int = 0) -> int:
        """Get a usage limit value for this tier."""
        return (self.limits or {}).get(limit_name, default)
