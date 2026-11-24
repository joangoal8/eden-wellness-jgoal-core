"""
LangChain Agent Service - Model-agnostic AI agent for the Eden wellness coach.
Supports OpenAI, Anthropic Claude, and Google Gemini.

Architecture follows clean code principles:
- State definitions: core/ai/state.py (shared across agents)
- Prompts: core/ai/prompts.py (versioned, testable)
- Tools: Defined here (agent-specific, connects to services)
"""
from typing import Any, AsyncGenerator, Literal
from uuid import uuid4

from langchain_core.messages import HumanMessage, AIMessage, SystemMessage
from langchain_core.language_models import BaseChatModel
from langgraph.graph import StateGraph, END
from langgraph.prebuilt import ToolNode

from core.config import get_settings
from core.ai.state import AgentState
from core.ai.prompts import EDEN_SYSTEM_PROMPT
from core.ai.base import BaseAgent, AgentFactory

settings = get_settings()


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

class EdenAgent(BaseAgent):
    """
    LangGraph-based AI agent for Eden.
    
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
        self.tools = []
        self.llm_with_tools = self.llm.bind_tools(self.tools) if self.tools else self.llm
        self.graph = self._build_graph()
    
    @property
    def name(self) -> str:
        return "Eden AI"
    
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
            full_messages = [SystemMessage(content=EDEN_SYSTEM_PROMPT)] + messages
            
            response = self.llm_with_tools.invoke(full_messages)
            return {"messages": [response]}
        
        # Build graph
        workflow = StateGraph(AgentState)
        
        # Add nodes
        workflow.add_node("agent", call_model)
        if self.tools:
            workflow.add_node("tools", ToolNode(self.tools))
        
        # Set entry point
        workflow.set_entry_point("agent")
        
        # Add edges
        if self.tools:
            workflow.add_conditional_edges(
                "agent",
                should_continue,
                {"tools": "tools", "end": END}
            )
            workflow.add_edge("tools", "agent")
        else:
            workflow.add_edge("agent", END)
        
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
AgentFactory.register("langchain", EdenAgent)
