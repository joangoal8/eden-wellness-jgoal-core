"""User profile model - extends Firebase Auth with app-specific data."""
from datetime import datetime
from uuid import UUID, uuid4

from sqlmodel import Field, SQLModel


class UserProfile(SQLModel, table=True):
    """Extended user profile for app-specific data.
    
    Firebase Auth handles authentication.
    This table stores additional user preferences and subscription data.
    """
    
    __tablename__ = "user_profiles"
    
    # Firebase UID as primary key (links to Firebase Auth)
    uid: str = Field(primary_key=True, max_length=128)
    
    # Profile data
    display_name: str | None = Field(default=None, max_length=100)
    region: str | None = Field(default=None, max_length=50)
    
    # Stripe subscription data
    stripe_customer_id: str | None = Field(default=None, max_length=100, index=True)
    subscription_id: str | None = Field(default=None, max_length=100)
    subscription_status: str = Field(default="none", max_length=20)  # none, trialing, active, past_due, canceled
    subscription_tier: str = Field(default="none", max_length=50)  # none, free, pro, premium, enterprise
    trial_ends_at: datetime | None = Field(default=None)
    current_period_end: datetime | None = Field(default=None)
    
    # Timestamps
    created_at: datetime = Field(default_factory=datetime.utcnow)
    updated_at: datetime = Field(default_factory=datetime.utcnow)
    
    @property
    def has_active_subscription(self) -> bool:
        """Check if user has an active or trialing subscription."""
        return self.subscription_status in ("active", "trialing")
    
    @property
    def is_trial_active(self) -> bool:
        """Check if user is in active trial period."""
        if self.subscription_status != "trialing":
            return False
        if self.trial_ends_at is None:
            return False
        return datetime.utcnow() < self.trial_ends_at


class ShowdownAccount(SQLModel, table=True):
    """Linked Pokémon Showdown account.
    
    Users can have multiple Showdown accounts (main, alts, testing).
    This enables proper replay attribution across all accounts.
    """
    
    __tablename__ = "showdown_accounts"
    
    id: UUID = Field(default_factory=uuid4, primary_key=True)
    user_id: str = Field(max_length=128, index=True)  # Firebase UID
    
    # Showdown account info
    username: str = Field(max_length=100, index=True)  # Showdown username
    display_name: str | None = Field(default=None, max_length=100)  # Optional friendly name
    
    # Account classification
    is_primary: bool = Field(default=False)  # Mark main account
    is_active: bool = Field(default=True)  # Can be disabled without deleting
    
    # Timestamps
    added_at: datetime = Field(default_factory=datetime.utcnow)
