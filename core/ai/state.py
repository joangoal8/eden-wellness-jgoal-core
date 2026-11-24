"""
Shared State Definitions for LangGraph Agents.

This module defines state schemas that can be shared across multiple agents
without creating circular dependencies. Following clean architecture principles.

Version: 1.0.0
"""
from typing import Annotated
from typing_extensions import TypedDict
from langgraph.graph.message import add_messages


class AgentState(TypedDict):
    """
    Base state for LangGraph agents.
    
    This state is shared across all Eden agents, enabling:
    - Multi-agent workflows
    - State handoffs between agents
    - Consistent conversation tracking
    
    Attributes:
        messages: Conversation history with automatic message accumulation
        session_id: Unique identifier for the conversation session
        user_id: Firebase UID of the authenticated user (for data access)
    """
    messages: Annotated[list, add_messages]
    session_id: str
    user_id: str | None
