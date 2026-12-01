"""
The app's account API, /v1/me (as the app's apps/api/src/http/app.ts): the synced state document,
consents, data export and account deletion, with the app's paths, bodies and error codes.
"""
import json
import logging
from datetime import timezone

import anthropic
from fastapi import APIRouter, Request, status
from fastapi.responses import JSONResponse, Response
from pydantic import ValidationError

from core.models.state import UserStateDocument
from core.schemas.contracts import CONSENT_PURPOSES, CONSENT_VERSION, ConsentDecision, UserState
from core.services.account import delete_account_data, delete_coach_sessions, export_account_data
from core.services.auth import delete_firebase_user
from core.services.consent import HEALTH_DATA, granted_purposes, latest_consents, record_consent
from core.utils.dependencies import CurrentUser, DBSession, RegisteredProfile

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/v1/me", tags=["app"])


def error(code: str, status_code: int) -> JSONResponse:
    return JSONResponse({"error": code}, status_code=status_code)


async def read_json(request: Request):
    try:
        return await request.json()
    except (json.JSONDecodeError, UnicodeDecodeError):
        return None


def state_document(state: UserState) -> dict:
    """The document as the app writes it: the contracts leave unset optional fields out, as zod expects."""
    return state.model_dump(mode="json", by_alias=True)


@router.get("/state")
async def get_state(session: DBSession, profile: RegisteredProfile):
    stored = await session.get(UserStateDocument, profile.uid)
    return stored.state if stored else error("not_found", status.HTTP_404_NOT_FOUND)


@router.put("/state")
async def put_state(request: Request, session: DBSession, profile: RegisteredProfile):
    """
    Last write wins on the document's own updatedAt: an older copy is refused with 409 so the app pulls first.

    Raises:
        403: Without the health_data_processing consent
        400: If the body is not a valid UserState
    """
    if HEALTH_DATA not in await granted_purposes(session, profile.uid):
        return error("consent_required", status.HTTP_403_FORBIDDEN)
    try:
        state = UserState.model_validate(await read_json(request))
    except ValidationError:
        return error("invalid_state", status.HTTP_400_BAD_REQUEST)

    updated_at = state.updated_at.astimezone(timezone.utc).replace(tzinfo=None)
    stored = await session.get(UserStateDocument, profile.uid)
    if stored and stored.updated_at > updated_at:
        return error("stale", status.HTTP_409_CONFLICT)
    if stored:
        stored.state, stored.updated_at = state_document(state), updated_at
    else:
        session.add(UserStateDocument(uid=profile.uid, state=state_document(state), updated_at=updated_at))
    await session.commit()
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.get("/consents")
async def get_consents(session: DBSession, profile: RegisteredProfile) -> dict:
    """The current version and purposes, and the latest decision for each purpose."""
    consents = await latest_consents(session, profile.uid)
    current = {
        purpose: {
            "purpose": purpose,
            "version": consent.version,
            "granted": consent.granted,
            "decidedAt": consent.created_at.replace(tzinfo=timezone.utc).isoformat().replace("+00:00", "Z"),
        }
        for purpose, consent in consents.items()
        if purpose in CONSENT_PURPOSES
    }
    return {"version": CONSENT_VERSION, "purposes": list(CONSENT_PURPOSES), "current": current}


@router.post("/consents")
async def post_consent(request: Request, session: DBSession, profile: RegisteredProfile):
    """Withdrawing health_data_processing erases the health data it covered (GDPR art. 7.3)."""
    try:
        decision = ConsentDecision.model_validate(await read_json(request))
    except ValidationError:
        return error("invalid_consent", status.HTTP_400_BAD_REQUEST)
    if decision.version != CONSENT_VERSION:
        return error("invalid_consent", status.HTTP_400_BAD_REQUEST)
    await record_consent(session, profile.uid, decision.purpose, decision.version, decision.granted)
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.get("/export")
async def export(session: DBSession, user: CurrentUser):
    data = await export_account_data(session, user["uid"], user.get("email"))
    return JSONResponse(data, headers={"content-disposition": 'attachment; filename="eden-export.json"'})


@router.delete("")
async def delete(session: DBSession, user: CurrentUser):
    """
    The coach's remote sessions, the data, then the Firebase sign-in: each step runs only when the previous one
    succeeded, so a failure never leaves anything without a record pointing at it. Safe to retry.
    """
    try:
        await delete_coach_sessions(session, user["uid"])
    except anthropic.AnthropicError:
        logger.exception("Coach session deletion failed for %s", user["uid"])
        return error("coach_history_not_deleted", status.HTTP_502_BAD_GATEWAY)
    await delete_account_data(session, user["uid"])
    try:
        delete_firebase_user(user["uid"])
    except Exception:
        logger.exception("Firebase user deletion failed for %s", user["uid"])
        return error("identity_not_deleted", status.HTTP_502_BAD_GATEWAY)
    return Response(status_code=status.HTTP_204_NO_CONTENT)
