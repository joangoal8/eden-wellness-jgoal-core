"""
Abstract Base Classes for AI Agents.

This module defines the interface contract that all AI agent implementations
must follow. This enables:
- Swapping agent frameworks (LangChain → AutoGen, CrewAI, custom, etc.)
- Easy testing with mock implementations
- Dependency inversion in routers

Design Pattern: Strategy Pattern + Factory Pattern
"""
from abc import ABC, abstractmethod
from typing import Any, AsyncGenerator, Literal


class BaseAgent(ABC):
    """
    Abstract base class for all AI agents.
    
    All agent implementations must inherit from this class and implement
    the abstract methods. This ensures consistent behavior across different
    AI frameworks while allowing flexibility in implementation.
    
    Example:
        class MyCustomAgent(BaseAgent):
            async def stream(self, message, session_id, history):
                # Custom implementation
                yield {"event": "chunk", "data": {"text": "Hello"}}
    """
    
    @abstractmethod
    async def stream(
        self,
        message: str,
        session_id: str | None = None,
        history: list[dict] | None = None,
        user_id: str | None = None,
    ) -> AsyncGenerator[dict[str, Any], None]:
        """
        Stream agent response with structured events.
        
        Args:
            message: User message to process
            session_id: Optional session ID for conversation continuity
            history: Optional list of previous messages [{role, content}]
            user_id: Optional user ID for personalized data access
        
        Yields:
            Event dictionaries with structure:
            {
                "event": str,  # Event type (session, thinking, chunk, tool_call, done, error)
                "data": dict   # Event-specific data
            }
        
        Event Types:
            - session: {"session_id": str}
            - thinking: {"status": str}
            - tool_call: {"tool": str, "args": dict}
            - tool_result: {"tool": str, "status": str}
            - chunk: {"text": str}
            - done: {"session_id": str, "message_id": str, "full_response": str}
            - error: {"error": str, "type": str}
        """
        ...
    
    @property
    @abstractmethod
    def name(self) -> str:
        """Human-readable name for this agent implementation."""
        ...
    
    @property
    @abstractmethod
    def framework(self) -> str:
        """Framework used by this agent (e.g., 'langchain', 'autogen', 'custom')."""
        ...


# Type alias for supported agent frameworks
AgentFramework = Literal["langchain", "autogen", "custom"]


class AgentFactory:
    """
    Factory for creating AI agent instances.
    
    Usage:
        agent = AgentFactory.create("langchain", provider="openai")
        async for event in agent.stream("Hello"):
            print(event)
    """
    
    _registry: dict[str, type[BaseAgent]] = {}
    
    @classmethod
    def register(cls, framework: str, agent_class: type[BaseAgent]) -> None:
        """Register an agent implementation for a framework."""
        cls._registry[framework] = agent_class
    
    @classmethod
    def create(
        cls,
        framework: AgentFramework = "langchain",
        **kwargs
    ) -> BaseAgent:
        """
        Create an agent instance.
        
        Args:
            framework: Which agent framework to use
            **kwargs: Framework-specific configuration (e.g., provider, model)
        
        Returns:
            Configured BaseAgent instance
        
        Raises:
            ValueError: If framework is not registered
        """
        if framework not in cls._registry:
            available = list(cls._registry.keys())
            raise ValueError(
                f"Unknown framework: {framework}. Available: {available}"
            )
        
        agent_class = cls._registry[framework]
        return agent_class(**kwargs)
    
    @classmethod
    def available_frameworks(cls) -> list[str]:
        """List registered frameworks."""
        return list(cls._registry.keys())


def get_agent(
    framework: AgentFramework = "langchain",
    **kwargs
) -> BaseAgent:
    """
    Convenience function to get an agent instance.
    
    This is the recommended entry point for routes and services.
    
    Args:
        framework: Which framework to use (default: langchain)
        **kwargs: Framework-specific options
    
    Returns:
        Configured agent instance
    """
    return AgentFactory.create(framework, **kwargs)
