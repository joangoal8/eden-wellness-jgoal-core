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
    
    This state is shared across all Goalytics agents, enabling:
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


class AnalyticsState(AgentState):
    """
    Extended state for analytics-focused agents.
    
    Includes additional context for replay/team analysis workflows.
    """
    current_replay_id: str | None
    current_team_id: str | None
    analysis_context: dict | None


class MatchupState(AgentState):
    """
    Extended state for matchup prediction agents.
    
    Tracks opponent information for lead prediction workflows.
    """
    opponent_team: list[str] | None
    my_team: list[str] | None
    format: str | None
