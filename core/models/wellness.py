"""Wellness profile and consent models."""
from datetime import datetime
from typing import Any
from uuid import UUID, uuid4

from sqlalchemy import JSON, Column
from sqlalchemy.dialects.postgresql import JSONB
from sqlmodel import Field, SQLModel

# JSONB on PostgreSQL, plain JSON elsewhere (tests)
JSONType = JSON().with_variant(JSONB(), "postgresql")


class WellnessProfile(SQLModel, table=True):
    """
    Onboarding questionnaire answers. One per user.

    Contains health data (body measurements, health flags): it can only be
    stored while the user has granted the health_data_processing consent.
    """
    __tablename__ = "eden_wellness_profiles"

    uid: str = Field(primary_key=True, max_length=128, foreign_key="eden_user_profiles.uid")
    schema_version: int = Field(default=1)
    answers: dict[str, Any] = Field(sa_column=Column(JSONType, nullable=False))

    created_at: datetime = Field(default_factory=datetime.utcnow)
    updated_at: datetime = Field(default_factory=datetime.utcnow)


class Consent(SQLModel, table=True):
    """
    Append-only consent log: each grant or withdrawal is a new row.

    The latest row per (user, consent_type) is the current state, and the
    history is kept as proof of consent.
    """
    __tablename__ = "eden_consents"

    id: UUID = Field(default_factory=uuid4, primary_key=True)
    user_id: str = Field(max_length=128, index=True, foreign_key="eden_user_profiles.uid")
    consent_type: str = Field(max_length=32)  # health_data_processing, ai_coach, terms, privacy
    version: str = Field(max_length=20)
    granted: bool

    created_at: datetime = Field(default_factory=datetime.utcnow)
