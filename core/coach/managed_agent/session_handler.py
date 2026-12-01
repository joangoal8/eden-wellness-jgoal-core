"""
The service's CoachModel on the Eden Coach Managed Agent (core.coach.managed_agent.agent_registry).

One Managed Agents session per coach conversation, linked to it in eden_conversations.agent_session_id, so the
agent keeps the conversation's history itself. Each turn opens the session's event stream, sends the person's
context and message, and runs the agent's custom tools here, where the person's data is, until the agent goes
idle. Text reaches the client through on_text as the model writes it (live previews), and the buffered
agent.message completes whatever previews were shed.

The service stops the turn when the client goes away (core.coach.service); then this interrupts the agent, so
nobody pays for a reply nobody reads.
"""
import asyncio
import logging
from typing import Any, Callable

import anthropic

from core.coach.agent import run_tool
from core.coach.service import ConversationRef
from core.coach.tools import CoachTool
from core.llm import managed_agent

logger = logging.getLogger(__name__)

ENVIRONMENT_NAME = "eden-coach-session-env"
# Custom tool calls per turn; the Messages engine allows 6 rounds of calls
MAX_TOOL_CALLS = 24
INTERRUPT_TIMEOUT_SECONDS = 5.0


class AgentSessionError(Exception):
    """The turn ended without the agent finishing it."""


class SessionUnusable(Exception):
    """The linked session no longer takes messages (deleted, terminated, or left waiting on a tool)."""


def _get(item: Any, *path: str) -> Any:
    """A field of an SDK event, model object or dict alike."""
    for name in path:
        item = item.get(name) if isinstance(item, dict) else getattr(item, name, None)
        if item is None:
            return None
    return item


def earlier_conversation(history: list[dict]) -> list[str]:
    """Turns stored before the conversation had a session (another engine, or a session that had to be replaced)."""
    if not history:
        return []
    lines = "\n".join(f"{turn['role']}: {turn['text']}" for turn in history)
    return [f"<earlier_conversation>\n{lines}\n</earlier_conversation>"]


class ManagedAgentCoachModel:
    def __init__(self, agent_id: str, api: anthropic.AsyncAnthropic | None = None):
        self.agent_id = agent_id
        self.api = api or managed_agent.client()
        self._environment_id: str | None = None

    async def run(
        self,
        *,
        system: str,
        history: list[dict],
        context: str,
        message: str,
        tools: list[CoachTool],
        on_text: Callable[[str], None],
        conversation: ConversationRef,
    ) -> str:
        # `system` is the Messages engine's; the deployed agent carries its own, composed by the registry
        offered = {tool.name: tool for tool in tools}
        store = conversation.store
        linked = await store.agent_session(conversation.user_id, conversation.conversation_id)
        if linked is not None:
            try:
                return await self._turn(linked, [context, message], offered, on_text)
            except SessionUnusable:
                logger.warning("coach.agent_session_replaced session=%s", linked)
        session_id = await self._open_session(conversation)
        return await self._turn(session_id, [*earlier_conversation(history), context, message], offered, on_text)

    async def _environment(self) -> str:
        if self._environment_id is None:
            self._environment_id = await managed_agent.find_or_create_environment(self.api, ENVIRONMENT_NAME)
        return self._environment_id

    async def _open_session(self, conversation: ConversationRef) -> str:
        session = await self.api.beta.sessions.create(
            agent=self.agent_id,
            environment_id=await self._environment(),
            metadata={"conversation_id": conversation.conversation_id},
        )
        # Linked before the turn runs, so account deletion finds it even if the turn fails
        await conversation.store.link_agent_session(conversation.user_id, conversation.conversation_id, session.id)
        return session.id

    async def _turn(self, session_id: str, texts: list[str], offered: dict[str, CoachTool], on_text: Callable[[str], None]) -> str:
        # Stream first: the stream only carries events from when it opens
        try:
            stream = await self.api.beta.sessions.events.stream(session_id, event_deltas=["agent.message"], timeout=None)
        except (anthropic.NotFoundError, anthropic.BadRequestError) as error:
            raise SessionUnusable(session_id) from error
        try:
            try:
                await self.api.beta.sessions.events.send(
                    session_id,
                    events=[{"type": "user.message", "content": [{"type": "text", "text": text} for text in texts]}],
                )
            except (anthropic.NotFoundError, anthropic.BadRequestError) as error:
                raise SessionUnusable(session_id) from error
            return await self._consume(session_id, stream, offered, on_text)
        except asyncio.CancelledError:
            await self._interrupt(session_id)
            raise
        finally:
            await stream.close()

    async def _consume(self, session_id: str, stream: Any, offered: dict[str, CoachTool], on_text: Callable[[str], None]) -> str:
        reply: list[str] = []
        previews: dict[str, str] = {}
        calls = 0
        async for event in stream:
            kind = _get(event, "type")
            if kind == "event_start":
                if _get(event, "event", "type") == "agent.message":
                    previews[_get(event, "event", "id")] = ""
            elif kind == "event_delta":
                event_id, text = _get(event, "event_id"), _get(event, "delta", "content", "text")
                if event_id in previews and text:
                    previews[event_id] += text
                    on_text(text)
            elif kind == "agent.message":
                text = "".join(block.text for block in event.content if block.type == "text")
                # Previews are a prefix of the message; deltas may be shed under load, never reordered
                shown = previews.pop(event.id, "")
                if text.startswith(shown) and len(text) > len(shown):
                    on_text(text[len(shown):])
                reply.append(text)
            elif kind == "agent.custom_tool_use":
                calls += 1
                content, is_error = self._run_tool(event, offered, calls)
                await self.api.beta.sessions.events.send(
                    session_id,
                    events=[{
                        "type": "user.custom_tool_result",
                        "custom_tool_use_id": event.id,
                        "content": [{"type": "text", "text": content}],
                        "is_error": is_error,
                    }],
                )
            elif kind == "span.model_request_end":
                logger.info("coach.agent_request session=%s usage=%s", session_id, _get(event, "model_usage"))
            elif kind == "session.status_idle":
                # Idle also while the agent waits on a tool result: only another reason ends the turn
                reason = _get(event, "stop_reason", "type") or "end_turn"
                if reason == "requires_action":
                    continue
                if reason != "end_turn":
                    raise AgentSessionError(f"Session {session_id} stopped: {reason}")
                return "".join(reply)
            elif kind == "session.status_terminated":
                raise AgentSessionError(f"Session {session_id} terminated")
            elif kind == "session.error":
                raise AgentSessionError(f"Session {session_id} error: {_get(event, 'error') or event}")
        raise AgentSessionError(f"Session {session_id} stream ended mid-turn")

    @staticmethod
    def _run_tool(event: Any, offered: dict[str, CoachTool], calls: int) -> tuple[str, bool]:
        name = event.name
        if calls > MAX_TOOL_CALLS:
            return "Tool limit reached for this reply: answer with what you already have.", True
        if name not in offered:
            # Declared on the agent but withheld for this person (eating support removes the nutrition estimate)
            return f"{name} is not available in this conversation. Follow the limits in the person's context.", True
        return run_tool(offered[name], name, event.input)

    async def _interrupt(self, session_id: str) -> None:
        try:
            await asyncio.wait_for(
                asyncio.shield(self.api.beta.sessions.events.send(session_id, events=[{"type": "user.interrupt"}])),
                INTERRUPT_TIMEOUT_SECONDS,
            )
        except Exception:
            logger.warning("coach.agent_interrupt_failed session=%s", session_id, exc_info=True)


async def delete_agent_sessions(session_ids: list[str]) -> None:
    """With the account: the sessions hold the conversations, tool results and any diary entries read in them."""
    if not session_ids:
        return
    api = managed_agent.client()
    for session_id in session_ids:
        try:
            await api.beta.sessions.delete(session_id)
        except anthropic.NotFoundError:
            pass  # Already deleted
