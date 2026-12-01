"""Weekly plan model."""
from datetime import date, datetime
from typing import Any
from uuid import UUID, uuid4

from sqlalchemy import Column, UniqueConstraint
from sqlmodel import Field, SQLModel

from core.models.wellness import JSONType


class PlanWeek(SQLModel, table=True):
    """
    A user's plan for one week (Monday to Sunday).

    `days` is the generated snapshot; the other JSON fields are the user's manual
    changes, which are kept when the week is regenerated. Days are 0 (Monday) to 6.
    """
    __tablename__ = "eden_plan_weeks"
    __table_args__ = (UniqueConstraint("user_id", "week_start", name="uq_eden_plan_weeks_user_week"),)

    id: UUID = Field(default_factory=uuid4, primary_key=True)
    user_id: str = Field(max_length=128, index=True, foreign_key="eden_user_profiles.uid")
    week_start: date  # Monday
    engine_version: int

    light_days: list[int] = Field(default_factory=list, sa_column=Column(JSONType, nullable=False))
    meal_choices: dict[str, str] = Field(default_factory=dict, sa_column=Column(JSONType, nullable=False))  # "day:slot" -> recipe id
    meal_portions: dict[str, float] = Field(default_factory=dict, sa_column=Column(JSONType, nullable=False))  # "day:slot" -> portion
    schedule_overrides: dict[str, str] = Field(default_factory=dict, sa_column=Column(JSONType, nullable=False))  # "day:task" -> "HH:MM"
    days: list[dict[str, Any]] = Field(default_factory=list, sa_column=Column(JSONType, nullable=False))

    generated_at: datetime = Field(default_factory=datetime.utcnow)
    created_at: datetime = Field(default_factory=datetime.utcnow)
    updated_at: datetime = Field(default_factory=datetime.utcnow)
