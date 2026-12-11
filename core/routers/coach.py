"""
The first coach endpoint, POST /v1/coach/messages (as the app's reference apps/api/src/http/app.ts), kept for
app builds released before the sessions API: the conversation id comes from the client, and nothing lists or
reads conversations back. The app now uses the sessions API, core.routers.ai_agents_coach, which runs the same turn.
"""
from fastapi import APIRouter, Request, status
from fastapi.responses import JSONResponse
from pydantic import ValidationError

from core.coach.store import DatabaseConversationStore
from core.routers.ai_agents_coach import CoachEngine, Engine, get_coach_engine, stream_turn, turn_state
from core.routers.me import error, read_json
from core.schemas.contracts import CoachRequest
from core.utils.dependencies import DBSession, RegisteredProfile

__all__ = ["CoachEngine", "get_coach_engine", "router"]

router = APIRouter(prefix="/v1/coach", tags=["app"])


@router.post("/messages", deprecated=True, summary="One coach turn (earlier app builds; use /ai-agents/v1/coach/sessions)")
async def post_message(request: Request, session: DBSession, profile: RegisteredProfile, engine: Engine):
    """
    Raises:
        400: Invalid request
        403: Without the coach consents (health_data_processing and ai_coach) for the current version
        404: Somebody else's conversation
        429: Over the daily message limit
        409: Before the app has synced its state
    """
    try:
        coach_request = CoachRequest.model_validate(await read_json(request))
    except ValidationError:
        return error("invalid_request", status.HTTP_400_BAD_REQUEST)
    conversations = DatabaseConversationStore(session)
    # The coach consent covers the recent diary the app sends with the message
    body = coach_request.model_dump(mode="json", by_alias=True)
    state = await turn_state(session, profile.uid, engine, conversations, body["conversationId"], must_exist=False)
    if isinstance(state, JSONResponse):
        return state
    return stream_turn(engine, conversations, profile.uid, state, body, announce=False)
