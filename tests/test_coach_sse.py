"""
The coach's server-sent events transport (core.coach.sse): what reaches the client around the CoachEvents.
"""
import asyncio
import json

import pytest

from core.coach import sse

pytestmark = pytest.mark.asyncio


async def collect(source, heartbeat_seconds=sse.HEARTBEAT_SECONDS) -> list[str]:
    return [chunk async for chunk in sse.coach_stream(source, heartbeat_seconds)]


def data(chunks: list[str]) -> list[dict]:
    return [json.loads(chunk[6:]) for chunk in chunks if chunk.startswith("data: ")]


async def turn(*events, pause=0.0, fail=False):
    for event in events:
        if pause:
            await asyncio.sleep(pause)
        yield event
    if fail:
        raise RuntimeError("boom")


async def test_opens_with_an_8_kb_comment_the_client_skips():
    chunks = await collect(turn({"type": "done"}))
    assert chunks[0].startswith(": ") and chunks[0].endswith("\n\n") and len(chunks[0]) > 8192
    assert chunks[1:] == ['data: {"type": "done"}\n\n']


async def test_frames_each_event_as_one_data_line_without_escaping():
    chunks = await collect(turn({"type": "text", "delta": "¿Qué tal?"}, {"type": "done"}))
    assert chunks[1] == 'data: {"type": "text", "delta": "¿Qué tal?"}\n\n'


async def test_sends_a_heartbeat_comment_while_the_turn_is_silent():
    chunks = await collect(turn({"type": "text", "delta": "Hola"}, {"type": "done"}, pause=0.05), heartbeat_seconds=0.02)
    assert sse.HEARTBEAT in chunks
    assert data(chunks) == [{"type": "text", "delta": "Hola"}, {"type": "done"}]


async def test_ends_with_done_after_an_error():
    chunks = await collect(turn({"type": "error", "code": "unavailable"}))
    assert data(chunks) == [{"type": "error", "code": "unavailable"}, {"type": "done"}]


async def test_reports_a_failure_after_the_stream_opened_as_an_error_then_done():
    chunks = await collect(turn({"type": "text", "delta": "Ho"}, fail=True))
    assert data(chunks) == [{"type": "text", "delta": "Ho"}, {"type": "error", "code": "unavailable"}, {"type": "done"}]


async def test_never_repeats_done():
    chunks = await collect(turn({"type": "text", "delta": "Hola"}, {"type": "done"}))
    assert [event["type"] for event in data(chunks)] == ["text", "done"]


async def test_closing_the_stream_stops_the_turn():
    """The client went away: the source is closed, which is how the service stops the model."""
    stopped = asyncio.Event()

    async def endless():
        try:
            yield {"type": "text", "delta": "Ho"}
            await asyncio.sleep(3600)
        finally:
            stopped.set()

    stream = sse.coach_stream(endless(), heartbeat_seconds=60)
    assert (await stream.__anext__()).startswith(": ")
    assert (await stream.__anext__()).startswith("data: ")
    reading = asyncio.ensure_future(stream.__anext__())
    await asyncio.sleep(0.01)
    reading.cancel()
    await asyncio.wait_for(stopped.wait(), 1)
