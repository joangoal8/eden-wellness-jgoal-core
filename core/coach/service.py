"""
One coach turn (as the app's apps/api/src/coach/service.ts): screen the message, run the model with
the person's tools, stream events, and store the turn only when it succeeded.
"""
import asyncio
from dataclasses import dataclass
from typing import AsyncIterator, Callable, Protocol

from core.coach.prompt import COACH_SYSTEM_PROMPT, render_user_context
from core.coach.safety import SafetyClassifier, assess_message, escalation_events
from core.coach.tools import CoachTool, ToolContext, build_coach_tools

HISTORY_TURNS = 20


class CoachModel(Protocol):
    async def run(
        self,
        *,
        system: str,
        history: list[dict],
        context: str,
        message: str,
        tools: list[CoachTool],
        on_text: Callable[[str], None],
        conversation: "ConversationRef",
    ) -> str:
        """Runs the agent loop and resolves with the full reply text."""
        ...


class ConversationStore(Protocol):
    async def recent(self, user_id: str, conversation_id: str, limit: int) -> list[dict]: ...

    async def append(self, user_id: str, conversation_id: str, turns: list[dict]) -> None: ...

    # Only for engines that keep the conversation themselves (the Managed Agent): its session id
    async def agent_session(self, user_id: str, conversation_id: str) -> str | None: ...

    async def link_agent_session(self, user_id: str, conversation_id: str, agent_session_id: str) -> None: ...


@dataclass(frozen=True)
class ConversationRef:
    user_id: str
    conversation_id: str
    store: ConversationStore


@dataclass(frozen=True)
class CoachDependencies:
    model: CoachModel
    classifier: SafetyClassifier
    conversations: ConversationStore
    # Tools the engine adds to the coach's own (the Managed Agent's psychology knowledge)
    extra_tools: tuple[CoachTool, ...] = ()


async def run_coach_turn(deps: CoachDependencies, user_id: str, state: dict, request: dict) -> AsyncIterator[dict]:
    """
    Yields CoachEvent dicts. `state` is the UserState document and `request` the CoachRequest, both
    camelCase; `request["journal"]` is present only when the person consented to share their diary.
    """
    conversation_id, message = request["conversationId"], request["message"]
    try:
        level = await assess_message(message, deps.classifier)
    except Exception:
        # Fail closed: a message that could not be screened never reaches the coach
        yield {"type": "error", "code": "unavailable"}
        return

    if level in ("crisis", "medical_urgent"):
        events = escalation_events(level)
        for event in events:
            yield event
        reply = "".join(event["delta"] for event in events if event["type"] == "text")
        await deps.conversations.append(user_id, conversation_id, [
            {"role": "user", "text": message},
            {"role": "assistant", "text": reply},
        ])
        yield {"type": "done"}
        return

    eating_support = level == "eating_risk" or "eating" in state["profile"]["healthFlags"]
    queue: asyncio.Queue[dict] = asyncio.Queue()
    journal = request.get("journal")
    context = ToolContext(state=state, today=request["date"], eating_support=eating_support, journal=journal, emit=queue.put_nowait)

    def announced(tool: CoachTool) -> CoachTool:
        def execute(args: dict):
            queue.put_nowait({"type": "tool", "name": tool.name})
            return tool.execute(args)

        return CoachTool(tool.name, tool.description, tool.input_schema, tool.input_model, execute)

    tools = [announced(tool) for tool in [*build_coach_tools(context), *deps.extra_tools]]
    history = await deps.conversations.recent(user_id, conversation_id, HISTORY_TURNS)
    run = asyncio.create_task(deps.model.run(
        system=COACH_SYSTEM_PROMPT,
        history=history,
        context=render_user_context(state, request["date"], request["timeZone"], eating_support, journal is not None),
        message=message,
        tools=tools,
        on_text=lambda delta: queue.put_nowait({"type": "text", "delta": delta}),
        conversation=ConversationRef(user_id, conversation_id, deps.conversations),
    ))

    try:
        while True:
            getter = asyncio.ensure_future(queue.get())
            done, _ = await asyncio.wait({getter, run}, return_when=asyncio.FIRST_COMPLETED)
            if getter in done:
                yield getter.result()
                continue
            getter.cancel()
            break
        while not queue.empty():
            yield queue.get_nowait()
    finally:
        # The client went away: stop the model rather than paying for a reply nobody reads
        if not run.done():
            run.cancel()

    reply = None if run.exception() else run.result()
    if not reply or not reply.strip():
        yield {"type": "error", "code": "unavailable"}
        return
    await deps.conversations.append(user_id, conversation_id, [
        {"role": "user", "text": message},
        {"role": "assistant", "text": reply},
    ])
    yield {"type": "done"}
