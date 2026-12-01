"""
Account router - Consents, data export and account deletion.

Apple requires in-app account deletion; GDPR requires access and portability.
"""
import logging
from datetime import datetime

import anthropic
from fastapi import APIRouter, HTTPException, status
from pydantic import BaseModel

from core.services.account import delete_account_data, delete_coach_sessions, export_account_data
from core.models.wellness import Consent
from core.services.auth import delete_firebase_user
from core.services.consent import (
    CONSENT_VERSIONS,
    ConsentType,
    is_granted,
    latest_consents,
    record_consent,
)
from core.utils.dependencies import CurrentUser, DBSession, RegisteredProfile

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/api/account", tags=["account"])


class ConsentStatus(BaseModel):
    """Current state of one consent."""
    consent_type: ConsentType
    required_version: str
    granted: bool  # Granted for the required version
    granted_version: str | None = None
    updated_at: datetime | None = None


class ConsentUpdateRequest(BaseModel):
    """Grant or withdraw a consent. The version must be the current one."""
    granted: bool
    version: str


def _status(consent_type: str, consent: Consent | None) -> ConsentStatus:
    return ConsentStatus(
        consent_type=consent_type,
        required_version=CONSENT_VERSIONS[consent_type],
        granted=is_granted(consent, consent_type),
        granted_version=consent.version if consent and consent.granted else None,
        updated_at=consent.created_at if consent else None,
    )


@router.get("/consents", response_model=list[ConsentStatus])
async def get_consents(
    session: DBSession,
    profile: RegisteredProfile,
) -> list[ConsentStatus]:
    """Current state of every consent the app asks for."""
    consents = await latest_consents(session, profile.uid)
    return [_status(consent_type, consents.get(consent_type)) for consent_type in CONSENT_VERSIONS]


@router.put("/consents/{consent_type}", response_model=ConsentStatus)
async def update_consent(
    consent_type: ConsentType,
    request: ConsentUpdateRequest,
    session: DBSession,
    profile: RegisteredProfile,
) -> ConsentStatus:
    """
    Grant or withdraw a consent.

    Withdrawing health_data_processing erases the health data it covered.

    Raises:
        409: If the version is not the current one (the app shows outdated text)
    """
    required = CONSENT_VERSIONS[consent_type]
    if request.version != required:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail={"error": "outdated_consent_version", "required_version": required},
        )

    consent = await record_consent(session, profile.uid, consent_type, request.version, request.granted)
    return _status(consent_type, consent)


@router.get("/export")
async def export_account(
    session: DBSession,
    user: CurrentUser,
) -> dict:
    """Download everything Eden stores about the current user, as JSON."""
    return await export_account_data(session, user["uid"], user.get("email"))


@router.delete("", status_code=status.HTTP_204_NO_CONTENT)
async def delete_account(
    session: DBSession,
    user: CurrentUser,
) -> None:
    """
    Permanently delete the account: the coach's remote sessions, all Eden data, then the Firebase sign-in.

    Each step runs only when the previous one succeeded, so a failure never leaves orphaned data.
    Safe to retry.

    Raises:
        502: If the coach's sessions could not be deleted (nothing was deleted), or the data was deleted but
             Firebase could not delete the sign-in
    """
    uid = user["uid"]
    try:
        await delete_coach_sessions(session, uid)
    except anthropic.AnthropicError:
        logger.exception("Coach session deletion failed for %s", uid)
        raise HTTPException(
            status_code=status.HTTP_502_BAD_GATEWAY,
            detail="Your coach conversations could not be deleted, so nothing was deleted. Please try again.",
        )
    await delete_account_data(session, uid)

    try:
        delete_firebase_user(uid)
    except Exception:
        logger.exception("Firebase user deletion failed for %s", uid)
        raise HTTPException(
            status_code=status.HTTP_502_BAD_GATEWAY,
            detail="Your data was deleted, but your sign-in could not be removed. Please try again.",
        )
