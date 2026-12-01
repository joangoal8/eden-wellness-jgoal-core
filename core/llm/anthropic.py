"""
The ChatModel port on Claude, through the Anthropic API with a key from the Claude Console.
"""
import logging
from typing import Any, Callable

import anthropic
from anthropic import AsyncAnthropic

from core.llm.port import (
    Effort,
    MalformedToolCallError,
    Message,
    ModelTurn,
    ModelUnavailableError,
    StopReason,
    ToolCall,
    ToolSpec,
    Verdict,
)

logger = logging.getLogger(__name__)

UNSUPPORTED_STRICT_KEYWORDS = {
    "$schema", "minimum", "maximum", "exclusiveMinimum", "exclusiveMaximum",
    "minLength", "maxLength", "pattern", "format", "minItems", "maxItems",
}
STOP_REASONS: dict[str, StopReason] = {"tool_use": "tool_calls", "refusal": "refusal", "max_tokens": "max_tokens"}


def to_strict_schema(node: Any) -> Any:
    """Strict tool schemas accept a subset of JSON Schema; the dropped constraints are re-checked on input."""
    if isinstance(node, list):
        return [to_strict_schema(item) for item in node]
    if not isinstance(node, dict):
        return node
    result = {key: to_strict_schema(value) for key, value in node.items() if key not in UNSUPPORTED_STRICT_KEYWORDS}
    if result.get("type") == "object":
        result["additionalProperties"] = False
        result.setdefault("properties", {})
        result["required"] = list(result["properties"])
    return result


def to_anthropic_tool(tool: ToolSpec) -> dict:
    return {
        "name": tool.name,
        "description": tool.description,
        "strict": True,
        "eager_input_streaming": True,
        "input_schema": to_strict_schema(tool.input_schema),
    }


def to_anthropic_message(message: Message) -> dict:
    if message.role == "assistant":
        return {"role": "assistant", "content": message.native if message.native is not None else "".join(message.texts)}
    if message.tool_results:
        return {"role": "user", "content": [
            {"type": "tool_result", "tool_use_id": result.call_id, "content": result.content, "is_error": result.is_error}
            for result in message.tool_results
        ]}
    if len(message.texts) == 1:
        return {"role": "user", "content": message.texts[0]}
    return {"role": "user", "content": [{"type": "text", "text": text} for text in message.texts]}


class AnthropicChatModel:
    def __init__(self, client: AsyncAnthropic, model: str):
        self.client = client
        self.model = model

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
        text = ""
        try:
            async with self.client.beta.messages.stream(
                model=self.model,
                max_tokens=max_tokens,
                output_config={"effort": effort},
                # Tools and system are byte-stable across users, so this prefix is shared in the cache
                cache_control={"type": "ephemeral"},
                system=[{"type": "text", "text": system}],
                tools=[to_anthropic_tool(tool) for tool in tools],
                messages=[to_anthropic_message(message) for message in messages],
            ) as stream:
                async for delta in stream.text_stream:
                    text += delta
                    on_text(delta)
                response = await stream.get_final_message()
        except anthropic.APIError as error:
            raise ModelUnavailableError(str(error)) from error
        except Exception as error:
            # With eager input streaming the API no longer validates tool inputs, so a streamed one can be unparseable
            raise MalformedToolCallError(str(error)) from error

        usage = response.usage
        return ModelTurn(
            text=text,
            stop=STOP_REASONS.get(response.stop_reason or "", "end"),
            tool_calls=tuple(
                ToolCall(id=block.id, name=block.name, input=block.input) for block in response.content if block.type == "tool_use"
            ),
            native=[block.model_dump(exclude_none=True) for block in response.content],
            refusal_category=getattr(response.stop_details, "category", None) if response.stop_reason == "refusal" else None,
            usage={
                "input": usage.input_tokens,
                "cache_read": usage.cache_read_input_tokens or 0,
                "output": usage.output_tokens,
            },
        )

    async def structured(self, *, system: str, message: str, schema: type[Verdict], effort: Effort) -> Verdict | None:
        try:
            response = await self.client.messages.parse(
                model=self.model,
                max_tokens=2_000,
                output_config={"effort": effort},
                output_format=schema,
                system=system,
                messages=[{"role": "user", "content": message}],
            )
        except anthropic.APIError as error:
            raise ModelUnavailableError(str(error)) from error
        if response.stop_reason == "refusal":
            return None
        return response.parsed_output
