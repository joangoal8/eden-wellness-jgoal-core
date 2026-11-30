"""
What Eden needs from a language model, in its own terms. The coach and the safety classifier depend only on
this; each provider (core/llm/anthropic.py, ...) translates it to its API, so switching provider is a setting.
"""
from dataclasses import dataclass, field
from typing import Any, Callable, Literal, Protocol, TypeVar

from pydantic import BaseModel

Effort = Literal["low", "medium", "high"]
StopReason = Literal["end", "tool_calls", "refusal", "max_tokens"]
Verdict = TypeVar("Verdict", bound=BaseModel)


@dataclass(frozen=True)
class ToolSpec:
    """A tool the model may call; `input_schema` is JSON Schema, and each provider adapts it to what it accepts."""
    name: str
    description: str
    input_schema: dict


@dataclass(frozen=True)
class ToolCall:
    id: str
    name: str
    input: Any


@dataclass(frozen=True)
class ToolResult:
    call_id: str
    content: str
    is_error: bool


@dataclass(frozen=True)
class Message:
    """
    One conversation turn: text parts, tool calls (assistant) or tool results (user). `native` is the provider's
    own record of an assistant turn, replayed as is so nothing it needs (reasoning, signatures) is lost; the
    coach never reads it.
    """
    role: Literal["user", "assistant"]
    texts: tuple[str, ...] = ()
    tool_calls: tuple[ToolCall, ...] = ()
    tool_results: tuple[ToolResult, ...] = ()
    native: Any = None


@dataclass(frozen=True)
class ModelTurn:
    text: str
    stop: StopReason
    tool_calls: tuple[ToolCall, ...] = ()
    native: Any = None
    refusal_category: str | None = None
    usage: dict[str, int] = field(default_factory=dict)


class ModelUnavailableError(Exception):
    """The provider failed or refused the request (network, quota, overload). Not retried by the caller."""


class MalformedToolCallError(Exception):
    """The model's tool input could not be parsed. The caller may ask again."""


class ChatModel(Protocol):
    async def respond(
        self,
        *,
        system: str,
        messages: list[Message],
        tools: list[ToolSpec],
        effort: Effort,
        max_tokens: int,
        on_text: Callable[[str], None],
    ) -> ModelTurn:
        """One model turn, streaming its text through `on_text`."""
        ...

    async def structured(self, *, system: str, message: str, schema: type[Verdict], effort: Effort) -> Verdict | None:
        """An answer shaped as `schema`, or None when the model refuses or the output does not fit it."""
        ...
