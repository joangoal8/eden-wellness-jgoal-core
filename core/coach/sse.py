"""
How the coach's events travel as server-sent events, with Nestra's transport rules where the app's contract
allows them: anti-buffering headers and an 8 KB comment first, so proxies (Google Front End in front of Cloud
Run, nginx) pass each event on at once; a heartbeat comment after 12 s of silence, so long tool rounds do not
hit idle timeouts; and `done` always as the last event, also after an `error`.

Events stay unnamed `data:` lines with the app's CoachEvent shapes, and the padding and heartbeats are SSE
comments, which the app's parser (apps/mobile/src/api/client.ts) skips.
"""
import asyncio
import json
import logging
from typing import AsyncIterator

logger = logging.getLogger(__name__)

HEADERS = {
    "content-encoding": "identity",
    "cache-control": "no-cache, no-transform",
    "connection": "keep-alive",
    "x-accel-buffering": "no",
}
PADDING = ": " + " " * 8192 + "\n\n"
HEARTBEAT = ": heartbeat\n\n"
HEARTBEAT_SECONDS = 12.0


def frame(event: dict) -> str:
    return f"data: {json.dumps(event, ensure_ascii=False)}\n\n"


async def _with_heartbeats(source: AsyncIterator[dict], seconds: float) -> AsyncIterator[dict | None]:
    """The source's events, and None after each `seconds` without one. Waiting never cancels the source's read."""
    iterator = source.__aiter__()
    pending: asyncio.Future | None = None
    try:
        while True:
            if pending is None:
                pending = asyncio.ensure_future(iterator.__anext__())
            done, _ = await asyncio.wait({pending}, timeout=seconds)
            if not done:
                yield None
                continue
            read, pending = pending, None
            try:
                event = read.result()
            except StopAsyncIteration:
                return
            yield event
    finally:
        if pending is not None:
            # The client went away mid-read: cancelling it ends the source, which runs its own cleanup
            pending.cancel()
        else:
            await iterator.aclose()


async def coach_stream(events: AsyncIterator[dict], heartbeat_seconds: float = HEARTBEAT_SECONDS) -> AsyncIterator[str]:
    yield PADDING
    last = None
    try:
        async for event in _with_heartbeats(events, heartbeat_seconds):
            if event is None:
                yield HEARTBEAT
                continue
            last = event["type"]
            yield frame(event)
    except Exception:
        logger.exception("coach.stream_failed")
        last = None
    if last == "done":
        return
    # A turn that ended any other way still tells the client why, then closes with `done`
    if last != "error":
        yield frame({"type": "error", "code": "unavailable"})
    yield frame({"type": "done"})
