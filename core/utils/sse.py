"""
SSE (Server-Sent Events) utilities for streaming responses.
"""
import json
from typing import Any, AsyncGenerator

from sse_starlette.sse import EventSourceResponse


def sse_event(event: str, data: dict[str, Any]) -> dict[str, Any]:
    """Format an SSE event."""
    return {
        "event": event,
        "data": json.dumps(data),
    }


async def create_sse_response(
    generator: AsyncGenerator[dict[str, Any], None]
) -> EventSourceResponse:
    """Create an SSE response from an async generator.
    
    The generator should yield dicts with 'event' and 'data' keys.
    """
    async def event_stream():
        async for item in generator:
            yield {
                "event": item.get("event", "message"),
                "data": json.dumps(item.get("data", {})),
            }
    
    return EventSourceResponse(event_stream())
