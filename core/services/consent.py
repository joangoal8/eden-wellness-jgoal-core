"""
Consent service.

Health data (body measurements, health flags, the synced plan state) is a special category under
GDPR art. 9: it is only stored while health_data_processing is granted. The purposes, their version
and their wire shape are the app's (core.schemas.contracts); terms and privacy are backend-only.
"""
from datetime import datetime
from typing import Literal

from fastapi import HTTPException, status
from sqlalchemy import delete, select
from sqlalchemy.ext.asyncio import AsyncSession

from core.models.chat import ChatMessage, Conversation
from core.models.plan import PlanWeek
from core.models.state import UserStateDocument
from core.models.wellness import Consent, WellnessProfile
from core.schemas.contracts import CONSENT_PURPOSES, CONSENT_VERSION

ConsentType = Literal["health_data_processing", "ai_coach", "terms", "privacy"]
HEALTH_DATA = "health_data_processing"

# Bump a version when its legal text changes: users must accept it again
CONSENT_VERSIONS: dict[str, str] = {
    **{purpose: CONSENT_VERSION for purpose in CONSENT_PURPOSES},
    "terms": "1",
    "privacy": "1",
}


async def latest_consents(session: AsyncSession, uid: str) -> dict[str, Consent]:
    """Latest consent row per type for a user."""
    result = await session.execute(
        select(Consent).where(Consent.user_id == uid).order_by(Consent.created_at)
    )
    return {consent.consent_type: consent for consent in result.scalars().all()}


def is_granted(consent: Consent | None, consent_type: str) -> bool:
    """Granted, and for the current version of the text."""
    return (
        consent is not None
        and consent.granted
        and consent.version == CONSENT_VERSIONS[consent_type]
    )


async def granted_purposes(session: AsyncSession, uid: str) -> set[str]:
    """The consents granted for their current version."""
    consents = await latest_consents(session, uid)
    return {consent_type for consent_type, consent in consents.items() if consent_type in CONSENT_VERSIONS and is_granted(consent, consent_type)}


async def require_health_consent(session: AsyncSession, uid: str) -> None:
    """Raise 403 unless the user has granted the current health_data_processing consent."""
    if HEALTH_DATA not in await granted_purposes(session, uid):
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail={
                "error": "consent_required",
                "consent_type": HEALTH_DATA,
                "version": CONSENT_VERSIONS[HEALTH_DATA],
                "message": "Accept the health data consent before saving your wellness profile.",
            },
        )


async def record_consent(
    session: AsyncSession,
    uid: str,
    consent_type: str,
    version: str,
    granted: bool,
) -> Consent:
    """
    Append a consent decision.

    Withdrawing health_data_processing erases the health data it covered (GDPR art. 7.3): the wellness
    profile, the plans derived from it, the synced state and the coach conversations about it. The
    consent log itself is kept as proof.
    """
    consent = Consent(
        user_id=uid,
        consent_type=consent_type,
        version=version,
        granted=granted,
        created_at=datetime.utcnow(),
    )
    session.add(consent)
    if consent_type == HEALTH_DATA and not granted:
        conversation_ids = select(Conversation.id).where(Conversation.user_id == uid)
        await session.execute(delete(ChatMessage).where(ChatMessage.conversation_id.in_(conversation_ids)))
        await session.execute(delete(Conversation).where(Conversation.user_id == uid))
        await session.execute(delete(UserStateDocument).where(UserStateDocument.uid == uid))
        await session.execute(delete(PlanWeek).where(PlanWeek.user_id == uid))
        await session.execute(delete(WellnessProfile).where(WellnessProfile.uid == uid))
    await session.commit()
    await session.refresh(consent)
    return consent
