"""
LangChain Agent Service - Model-agnostic AI agent with tools for gaming analytics.
Supports OpenAI, Anthropic Claude, and Google Gemini.

Architecture follows clean code principles:
- State definitions: core/ai/state.py (shared across agents)
- Prompts: core/ai/prompts.py (versioned, testable)
- Tools: Defined here (agent-specific, connects to services)
"""
from typing import Any, AsyncGenerator, Literal
from uuid import uuid4
import json

from langchain_core.messages import HumanMessage, AIMessage, SystemMessage
from langchain_core.tools import tool
from langchain_core.language_models import BaseChatModel
from langgraph.graph import StateGraph, END
from langgraph.prebuilt import ToolNode

from core.config import get_settings
from core.ai.state import AgentState
from core.ai.prompts import GOALYTICS_SYSTEM_PROMPT
from core.ai.base import BaseAgent, AgentFactory

settings = get_settings()


# ============================================================================
# TOOLS (Placeholder implementations - will connect to real services)
# ============================================================================

@tool
def get_user_replays(
    limit: int = 5,
    format: str | None = None,
    opponent: str | None = None
) -> str:
    """Fetch the user's recent battle replays.
    
    Args:
        limit: Maximum number of replays to fetch (default 5)
        format: Filter by battle format (e.g., 'gen9vgc2026regf')
        opponent: Filter by opponent name
    
    Returns:
        JSON string with replay summaries
    """
    # TODO: Connect to actual ReplayService
    return json.dumps({
        "replays": [
            {
                "id": "example-1",
                "format": "gen9vgc2026regf",
                "opponent": "ExamplePlayer",
                "result": "win",
                "turns": 12,
                "my_leads": ["Incineroar", "Rillaboom"],
                "opponent_leads": ["Flutter Mane", "Urshifu"],
            }
        ],
        "total": 1,
        "note": "This is placeholder data. Connect to ReplayService for real data."
    })


@tool
def get_replay_analysis(replay_id: str) -> str:
    """Get detailed analysis of a specific replay.
    
    Args:
        replay_id: The ID of the replay to analyze
    
    Returns:
        JSON string with detailed replay data including turn logs
    """
    # TODO: Connect to actual ReplayService
    return json.dumps({
        "replay_id": replay_id,
        "format": "gen9vgc2026regf",
        "turns": 12,
        "winner": "p1",
        "key_moments": [
            {"turn": 1, "event": "Fake Out on Flutter Mane prevented setup"},
            {"turn": 5, "event": "Rillaboom Tera Fire to survive Incineroar Flare Blitz"},
        ],
        "note": "Placeholder analysis. Connect to ReplayService for real data."
    })


@tool
def get_team_analysis(team_name: str | None = None) -> str:
    """Analyze the user's team composition for strengths and weaknesses.
    
    Args:
        team_name: Name of the team to analyze (uses most recent if not specified)
    
    Returns:
        JSON string with team analysis
    """
    # TODO: Connect to actual TeamService
    return json.dumps({
        "team_name": team_name or "Current Team",
        "pokemon": [
            {"species": "Incineroar", "role": "Support/Pivot"},
            {"species": "Rillaboom", "role": "Terrain Control"},
            {"species": "Urshifu-Rapid-Strike", "role": "Physical Sweeper"},
            {"species": "Flutter Mane", "role": "Special Attacker"},
        ],
        "type_weaknesses": ["Ground", "Rock"],
        "speed_control": ["Tailwind via Whimsicott"],
        "note": "Placeholder. Connect to TeamService for real analysis."
    })


@tool  
def get_matchup_stats(opponent_pokemon: list[str]) -> str:
    """Get historical win rates against specific Pokémon or team archetypes.
    
    Args:
        opponent_pokemon: List of opponent Pokémon to check matchup data for
    
    Returns:
        JSON string with matchup statistics
    """
    # TODO: Connect to actual AnalyticsService
    return json.dumps({
        "opponent_core": opponent_pokemon,
        "games_played": 15,
        "win_rate": 0.67,
        "common_leads_against": ["Incineroar", "Rillaboom"],
        "note": "Placeholder stats. Connect to AnalyticsService for real data."
    })


# ============================================================================
# MODEL FACTORY (Model-Agnostic)
# ============================================================================

def create_chat_model(
    provider: Literal["openai", "anthropic", "gemini"] | None = None,
    model: str | None = None,
    temperature: float = 0.7,
) -> BaseChatModel:
    """Create a LangChain chat model based on configured provider.
    
    Args:
        provider: Override the default provider
        model: Override the default model name
        temperature: Model temperature
    
    Returns:
        Configured LangChain chat model
    """
    provider = provider or settings.default_ai_provider
    
    if provider == "openai":
        from langchain_openai import ChatOpenAI
        return ChatOpenAI(
            api_key=settings.openai_api_key,
            model=model or "gpt-4-turbo",
            temperature=temperature,
            streaming=True,
        )
    
    elif provider == "anthropic":
        from langchain_anthropic import ChatAnthropic
        return ChatAnthropic(
            api_key=settings.anthropic_api_key,
            model=model or "claude-3-5-sonnet-20241022",
            temperature=temperature,
            streaming=True,
        )
    
    elif provider == "gemini":
        from langchain_google_genai import ChatGoogleGenerativeAI
        return ChatGoogleGenerativeAI(
            google_api_key=settings.google_api_key,
            model=model or "gemini-1.5-pro",
            temperature=temperature,
            streaming=True,
        )
    
    else:
        raise ValueError(f"Unknown provider: {provider}")


# ============================================================================
# LANGGRAPH AGENT IMPLEMENTATION
# ============================================================================

class GoalyticsAgent(BaseAgent):
    """
    LangGraph-based AI agent for Goalytics.
    
    Implements the BaseAgent interface using LangChain/LangGraph framework.
    Supports multiple LLM providers (OpenAI, Anthropic, Gemini).
    """
    
    def __init__(
        self,
        provider: Literal["openai", "anthropic", "gemini"] | None = None,
        model: str | None = None,
    ):
        self._provider = provider
        self._model = model
        self.llm = create_chat_model(provider, model)
        self.tools = [get_user_replays, get_replay_analysis, get_team_analysis, get_matchup_stats]
        self.llm_with_tools = self.llm.bind_tools(self.tools)
        self.graph = self._build_graph()
    
    @property
    def name(self) -> str:
        return "Goalytics AI"
    
    @property
    def framework(self) -> str:
        return "langchain"
    
    def _build_graph(self) -> StateGraph:
        """Build the LangGraph workflow."""
        
        def should_continue(state: AgentState) -> Literal["tools", "end"]:
            """Decide whether to call tools or end."""
            messages = state["messages"]
            last_message = messages[-1]
            
            if hasattr(last_message, "tool_calls") and last_message.tool_calls:
                return "tools"
            return "end"
        
        def call_model(state: AgentState) -> dict:
            """Call the LLM."""
            messages = state["messages"]
            
            # Prepend system message
            full_messages = [SystemMessage(content=GOALYTICS_SYSTEM_PROMPT)] + messages
            
            response = self.llm_with_tools.invoke(full_messages)
            return {"messages": [response]}
        
        # Build graph
        workflow = StateGraph(AgentState)
        
        # Add nodes
        workflow.add_node("agent", call_model)
        workflow.add_node("tools", ToolNode(self.tools))
        
        # Set entry point
        workflow.set_entry_point("agent")
        
        # Add edges
        workflow.add_conditional_edges(
            "agent",
            should_continue,
            {"tools": "tools", "end": END}
        )
        workflow.add_edge("tools", "agent")
        
        return workflow.compile()
    
    async def stream(
        self, 
        message: str, 
        session_id: str | None = None,
        history: list[dict] | None = None,
    ) -> AsyncGenerator[dict[str, Any], None]:
        """Stream agent response with events.
        
        Args:
            message: User message
            session_id: Optional session ID for conversation continuity
            history: Optional conversation history
        
        Yields:
            Event dictionaries with type and data
        """
        session_id = session_id or str(uuid4())
        
        # Build message history
        messages = []
        if history:
            for msg in history:
                if msg["role"] == "user":
                    messages.append(HumanMessage(content=msg["content"]))
                elif msg["role"] == "assistant":
                    messages.append(AIMessage(content=msg["content"]))
        
        # Add current message
        messages.append(HumanMessage(content=message))
        
        # Initial state
        state = AgentState(messages=messages, session_id=session_id)
        
        yield {"event": "session", "data": {"session_id": session_id}}
        yield {"event": "thinking", "data": {"status": "Processing your request..."}}
        
        # Stream through graph
        full_response = ""
        
        async for event in self.graph.astream_events(state, version="v2"):
            kind = event["event"]
            
            if kind == "on_chat_model_stream":
                chunk = event["data"]["chunk"]
                if hasattr(chunk, "content") and chunk.content:
                    full_response += chunk.content
                    yield {"event": "chunk", "data": {"text": chunk.content}}
            
            elif kind == "on_tool_start":
                tool_name = event["name"]
                tool_input = event["data"].get("input", {})
                yield {
                    "event": "tool_call", 
                    "data": {"tool": tool_name, "args": tool_input}
                }
            
            elif kind == "on_tool_end":
                tool_name = event["name"]
                yield {
                    "event": "tool_result",
                    "data": {"tool": tool_name, "status": "completed"}
                }
        
        yield {
            "event": "done",
            "data": {
                "session_id": session_id,
                "message_id": str(uuid4()),
                "full_response": full_response,
            }
        }


# ============================================================================
# FACTORY REGISTRATION
# ============================================================================

# Register this agent implementation with the factory
AgentFactory.register("langchain", GoalyticsAgent)
