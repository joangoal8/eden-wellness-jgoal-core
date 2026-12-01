"""
The coach endpoint, POST /v1/coach/messages (as the app's apps/api/src/http/app.ts): consent, daily
limit and state checks, then the turn streamed as server-sent events with the app's CoachEvent contract
(transport in core.coach.sse). Refusals are JSON errors sent before the stream opens.
"""
import logging
from dataclasses import dataclass
from datetime import datetime, timedelta
from functools import lru_cache
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Request, status
from fastapi.responses import StreamingResponse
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
from core.models.state import UserStateDocument
from core.routers.me import error, read_json
from core.schemas.contracts import COACH_PURPOSES, CoachRequest
from core.services.consent import granted_purposes
from core.utils.dependencies import DBSession, RegisteredProfile

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/v1/coach", tags=["app"])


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


@router.post("/messages")
async def post_message(request: Request, session: DBSession, profile: RegisteredProfile, engine: Engine):
    """
    Raises:
        400: Invalid request
        403: Without the coach consents (health_data_processing and ai_coach) for the current version
        429: Over the daily message limit
        409: Before the app has synced its state
    """
    try:
        coach_request = CoachRequest.model_validate(await read_json(request))
    except ValidationError:
        return error("invalid_request", status.HTTP_400_BAD_REQUEST)
    uid = profile.uid

    granted = await granted_purposes(session, uid)
    if not all(purpose in granted for purpose in COACH_PURPOSES):
        return error("consent_required", status.HTTP_403_FORBIDDEN)
    # The coach consent covers the recent diary the app sends with the message
    body = coach_request.model_dump(mode="json", by_alias=True)

    conversations = DatabaseConversationStore(session)
    owner = await conversations.owner(body["conversationId"])
    if owner is not None and owner != uid:
        return error("not_found", status.HTTP_404_NOT_FOUND)
    used = await conversations.count_user_messages_since(uid, datetime.utcnow() - timedelta(days=1))
    if used >= engine.daily_limit:
        return error("rate_limited", status.HTTP_429_TOO_MANY_REQUESTS)
    stored = await session.get(UserStateDocument, uid)
    if not stored:
        return error("state_required", status.HTTP_409_CONFLICT)

    deps = CoachDependencies(
        model=engine.model, classifier=engine.classifier, conversations=conversations, extra_tools=engine.extra_tools,
    )

    async def events():
        async for event in run_coach_turn(deps, uid, stored.state, body):
            if event["type"] == "safety":
                logger.warning("coach.safety_escalation level=%s", event["level"])
            yield event

    return StreamingResponse(sse.coach_stream(events()), media_type="text/event-stream", headers=sse.HEADERS)
