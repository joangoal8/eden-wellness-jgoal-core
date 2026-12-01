"""
Chat models for persistent conversation history.
"""
from datetime import datetime
from uuid import UUID, uuid4
from typing import Optional, List

from sqlalchemy import Column, String, DateTime, ForeignKey, Text
from sqlmodel import Field, Relationship, SQLModel

from core.models.wellness import JSONType

class Conversation(SQLModel, table=True):
    """
    Represents a persistent chat conversation (Topic/Thread).
    """
    __tablename__ = "eden_conversations"

    id: UUID = Field(default_factory=uuid4, primary_key=True)
    user_id: str = Field(index=True)  # Firebase UID
    title: Optional[str] = Field(default=None)
    # The coach's Managed Agents session for this conversation, when the coach runs on the Managed Agent
    agent_session_id: Optional[str] = Field(default=None)
    created_at: datetime = Field(default_factory=datetime.utcnow)
    updated_at: datetime = Field(default_factory=datetime.utcnow)

    # Relationship
    messages: List["ChatMessage"] = Relationship(back_populates="conversation", sa_relationship_kwargs={"cascade": "all, delete"})


class ChatMessage(SQLModel, table=True):
    """
    Individual message within a conversation.
    """
    __tablename__ = "eden_chat_messages"

    id: UUID = Field(default_factory=uuid4, primary_key=True)
    conversation_id: UUID = Field(foreign_key="eden_conversations.id", index=True)
    role: str = Field(..., description="user, assistant, or system")
    content: str = Field(sa_column=Column(Text))
    
    # AI-specific metadata (tokens, model used, tool calls, recommended actions)
    meta_data: Optional[dict] = Field(default=None, sa_column=Column(JSONType))
    
    created_at: datetime = Field(default_factory=datetime.utcnow)

    # Relationship
    conversation: Optional[Conversation] = Relationship(back_populates="messages")
