"""User profile model - extends Firebase Auth with app-specific data."""
from datetime import datetime

from sqlmodel import Field, SQLModel


class UserProfile(SQLModel, table=True):
    """Extended user profile for app-specific data.
    
    Firebase Auth handles authentication.
    This table stores additional user preferences.
    """
    
    __tablename__ = "eden_user_profiles"
    
    # Firebase UID as primary key (links to Firebase Auth)
    uid: str = Field(primary_key=True, max_length=128)
    
    # Profile data
    display_name: str | None = Field(default=None, max_length=100)
    region: str | None = Field(default=None, max_length=50)
    timezone: str | None = Field(default=None, max_length=64)  # IANA name, e.g. Europe/Madrid
    locale: str | None = Field(default=None, max_length=16)  # e.g. es-ES
    
    # Timestamps
    created_at: datetime = Field(default_factory=datetime.utcnow)
    updated_at: datetime = Field(default_factory=datetime.utcnow)
