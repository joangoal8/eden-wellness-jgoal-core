"""The state document the app syncs."""
from datetime import datetime
from typing import Any

from sqlalchemy import Column
from sqlmodel import Field, SQLModel

from core.models.wellness import JSONType


class UserStateDocument(SQLModel, table=True):
    """
    The app's UserState (profile, week adjustments, completions, check-ins, reviews and diary), one per user.

    Health data: stored only while health_data_processing is granted. The coach never reads the stored diary,
    only the recent excerpt the app sends with a message, under ai_coach. Last write wins on the document's own updatedAt.
    """
    __tablename__ = "eden_user_states"

    uid: str = Field(primary_key=True, max_length=128, foreign_key="eden_user_profiles.uid")
    state: dict[str, Any] = Field(sa_column=Column(JSONType, nullable=False))
    updated_at: datetime  # The document's updatedAt, in UTC

    stored_at: datetime = Field(default_factory=datetime.utcnow)
