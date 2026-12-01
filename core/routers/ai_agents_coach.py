"""
The Eden Coach's conversations (sessions), as Nestra's AI agent routers: open a session with its first message,
continue it, list the person's sessions and read one back.

The scope
---------
The person comes from the verified Firebase token; no endpoint takes a user id. A session that is not the
caller's answers 404, never 403, which would confirm that somebody else's conversation exists.

The session id is Eden's conversation id (eden_conversations.id), never the Managed Agents session behind it.

SSE protocol
------------
The app's CoachEvents (core.coach.sse: unnamed `data:` lines, padding, heartbeats, `done` last), opened by
the session's id so a client can continue or read back the conversation it just started:

    data: {"type": "session", "sessionId": "..."}
    data: {"type": "text", "delta": "..."}          (tool, citation, proposal, safety and error as the app's)
    data: {"type": "done"}

Refusals are JSON errors sent before the stream opens, as on the app's /v1/coach/messages.
"""
import logging
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from functools import lru_cache
from typing import Annotated, AsyncIterator
from uuid import UUID, uuid4

from fastapi import APIRouter, Depends, HTTPException, Query, Request, status
from fastapi.responses import JSONResponse, StreamingResponse
from pydantic import ValidationError

from core.coach import sse
from core.coach.agent import AgentCoachModel, ModelSafetyClassifier
from core.coach.managed_agent.session_handler import ManagedAgentCoachModel
from core.coach.psychology import build_psychology_tools
from core.coach.safety import SafetyClassifier
from core.coach.service import CoachDependencies, CoachModel, run_coach_turn
from core.coach.store import DatabaseConversationStore
from core.coach.tools import CoachTool
from core.config import get_settings
from core.llm import providers
from core.models.chat import ChatMessage, Conversation
from core.models.state import UserStateDocument
from core.routers.me import error, read_json
from core.schemas.contracts import COACH_PURPOSES, CoachMessage, Contract
from core.services.consent import granted_purposes
from core.utils.dependencies import DBSession, RegisteredProfile

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/ai-agents/v1/coach", tags=["Coach AI Agent"])


@dataclass(frozen=True)
class CoachEngine:
    model: CoachModel
    classifier: SafetyClassifier
    daily_limit: int
    extra_tools: tuple[CoachTool, ...] = ()


@lru_cache
def _engine() -> CoachEngine:
    """The Managed Agent when EDEN_COACH_AGENT_ID is set, else the Messages API loop. Screening is the same for both."""
    settings = get_settings()
    model = providers.chat_models(settings)
    classifier = ModelSafetyClassifier(model(settings.safety_model))
    if settings.eden_coach_agent_id:
        return CoachEngine(
            model=ManagedAgentCoachModel(settings.eden_coach_agent_id),
            classifier=classifier,
            daily_limit=settings.coach_daily_limit,
            extra_tools=tuple(build_psychology_tools()),
        )
    return CoachEngine(model=AgentCoachModel(model(settings.coach_model)), classifier=classifier, daily_limit=settings.coach_daily_limit)


def get_coach_engine() -> CoachEngine:
    """The configured LLM provider (LLM_PROVIDER); tests override this dependency with a fake model and classifier."""
    if not providers.is_configured(get_settings()):
        raise HTTPException(status_code=status.HTTP_503_SERVICE_UNAVAILABLE, detail={"error": "unavailable"})
    return _engine()


Engine = Annotated[CoachEngine, Depends(get_coach_engine)]


async def turn_state(
    session: DBSession, uid: str, engine: CoachEngine, conversations: DatabaseConversationStore, conversation_id: str, *, must_exist: bool,
) -> dict | JSONResponse:
    """
    The person's state for a turn, or the refusal to send before the stream opens:
    403 without the coach consents, 404 for somebody else's conversation (or a missing one when it must exist),
    429 over the daily limit, 409 before the app has synced its state.
    """
    granted = await granted_purposes(session, uid)
    if not all(purpose in granted for purpose in COACH_PURPOSES):
        return error("consent_required", status.HTTP_403_FORBIDDEN)
    owner = await conversations.owner(conversation_id)
    if (owner is None and must_exist) or (owner is not None and owner != uid):
        return error("not_found", status.HTTP_404_NOT_FOUND)
    used = await conversations.count_user_messages_since(uid, datetime.utcnow() - timedelta(days=1))
    if used >= engine.daily_limit:
        return error("rate_limited", status.HTTP_429_TOO_MANY_REQUESTS)
    stored = await session.get(UserStateDocument, uid)
    if not stored:
        return error("state_required", status.HTTP_409_CONFLICT)
    return stored.state


def stream_turn(
    engine: CoachEngine, conversations: DatabaseConversationStore, uid: str, state: dict, body: dict, *, announce: bool,
) -> StreamingResponse:
    """The turn as server-sent events; `announce` opens the stream with the session's id."""
    deps = CoachDependencies(
        model=engine.model, classifier=engine.classifier, conversations=conversations, extra_tools=engine.extra_tools,
    )

    async def events() -> AsyncIterator[dict]:
        if announce:
            yield {"type": "session", "sessionId": body["conversationId"]}
        async for event in run_coach_turn(deps, uid, state, body):
            if event["type"] == "safety":
                logger.warning("coach.safety_escalation level=%s", event["level"])
            yield event

    return StreamingResponse(sse.coach_stream(events()), media_type="text/event-stream", headers=sse.HEADERS)


def _session_id(value: str) -> str | None:
    """The path's session id, or None when it cannot name one (answered as a missing session)."""
    try:
        return str(UUID(value))
    except ValueError:
        return None


def _iso(moment: datetime) -> str:
    return moment.replace(tzinfo=timezone.utc).isoformat().replace("+00:00", "Z")


class SessionSummary(Contract):
    session_id: str
    # The first message, shortened; null until a turn has been stored
    title: str | None
    created_at: str
    last_message_at: str


class SessionList(Contract):
    sessions: list[SessionSummary]
    has_more: bool


class SessionMessage(Contract):
    role: str
    text: str
    created_at: str


class SessionDetail(SessionSummary):
    messages: list[SessionMessage]


def _summary(conversation: Conversation) -> dict:
    return {
        "session_id": str(conversation.id),
        "title": conversation.title,
        "created_at": _iso(conversation.created_at),
        "last_message_at": _iso(conversation.updated_at),
    }


def _message(message: ChatMessage) -> dict:
    return {"role": message.role, "text": message.content, "created_at": _iso(message.created_at)}


@router.post(
    "/sessions",
    summary="Start a conversation with the coach",
    description="Opens a session and streams the coach's first reply as SSE; the first event carries the session's id.",
    responses={400: {}, 403: {}, 409: {}, 429: {}, 503: {}},
)
async def create_session(request: Request, session: DBSession, profile: RegisteredProfile, engine: Engine):
    try:
        message = CoachMessage.model_validate(await read_json(request))
    except ValidationError:
        return error("invalid_request", status.HTTP_400_BAD_REQUEST)
    conversations = DatabaseConversationStore(session)
    session_id = str(uuid4())
    state = await turn_state(session, profile.uid, engine, conversations, session_id, must_exist=False)
    if isinstance(state, JSONResponse):
        return state
    await conversations.open(profile.uid, session_id)
    # The coach consent covers the recent diary the app sends with the message
    body = {**message.model_dump(mode="json", by_alias=True), "conversationId": session_id}
    return stream_turn(engine, conversations, profile.uid, state, body, announce=True)


@router.post(
    "/sessions/{session_id}",
    summary="Continue a conversation",
    description="Sends the next message of a session and streams the coach's reply as SSE.",
    responses={400: {}, 403: {}, 404: {"description": "No such session for this person."}, 409: {}, 429: {}, 503: {}},
)
async def send_message(session_id: str, request: Request, session: DBSession, profile: RegisteredProfile, engine: Engine):
    try:
        message = CoachMessage.model_validate(await read_json(request))
    except ValidationError:
        return error("invalid_request", status.HTTP_400_BAD_REQUEST)
    conversation_id = _session_id(session_id)
    if conversation_id is None:
        return error("not_found", status.HTTP_404_NOT_FOUND)
    conversations = DatabaseConversationStore(session)
    state = await turn_state(session, profile.uid, engine, conversations, conversation_id, must_exist=True)
    if isinstance(state, JSONResponse):
        return state
    body = {**message.model_dump(mode="json", by_alias=True), "conversationId": conversation_id}
    return stream_turn(engine, conversations, profile.uid, state, body, announce=True)


@router.get(
    "/sessions",
    response_model=SessionList,
    summary="The person's conversations, the most recently used first",
)
async def list_sessions(
    session: DBSession,
    profile: RegisteredProfile,
    limit: int = Query(20, ge=1, le=100),
    offset: int = Query(0, ge=0),
):
    rows, has_more = await DatabaseConversationStore(session).sessions(profile.uid, limit, offset)
    return {"sessions": [_summary(row) for row in rows], "has_more": has_more}


@router.get(
    "/sessions/{session_id}",
    response_model=SessionDetail,
    summary="Read a conversation back",
    description=(
        "The session and its messages in order: the text of each turn, as stored. Tool calls, proposals and "
        "citations are not kept."
    ),
    responses={404: {"description": "No such session for this person."}},
)
async def get_session(session_id: str, session: DBSession, profile: RegisteredProfile):
    conversation_id = _session_id(session_id)
    found = conversation_id and await DatabaseConversationStore(session).transcript(profile.uid, conversation_id)
    if not found:
        return error("not_found", status.HTTP_404_NOT_FOUND)
    conversation, messages = found
    return {
        **_summary(conversation),
        "messages": [_message(message) for message in messages],
    }
