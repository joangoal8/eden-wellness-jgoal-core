"""
Consent service.

Health data (body measurements, health flags) is a special category under
GDPR art. 9: it is only stored while the health_data consent is granted.
"""
from datetime import datetime
from typing import Literal

from fastapi import HTTPException, status
from sqlalchemy import delete, select
from sqlalchemy.ext.asyncio import AsyncSession

from core.models.plan import PlanWeek
from core.models.wellness import Consent, WellnessProfile

ConsentType = Literal["terms", "privacy", "health_data"]

# Bump a version when its legal text changes: users must accept it again
CONSENT_VERSIONS: dict[str, str] = {
    "terms": "1",
    "privacy": "1",
    "health_data": "1",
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


async def require_health_consent(session: AsyncSession, uid: str) -> None:
    """Raise 403 unless the user has granted the current health_data consent."""
    consents = await latest_consents(session, uid)
    if not is_granted(consents.get("health_data"), "health_data"):
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail={
                "error": "consent_required",
                "consent_type": "health_data",
                "version": CONSENT_VERSIONS["health_data"],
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

    Withdrawing health_data also deletes the wellness profile and the plans
    derived from it, since there is no longer a legal basis to keep them.
    """
    consent = Consent(
        user_id=uid,
        consent_type=consent_type,
        version=version,
        granted=granted,
        created_at=datetime.utcnow(),
    )
    session.add(consent)
    if consent_type == "health_data" and not granted:
        await session.execute(delete(PlanWeek).where(PlanWeek.user_id == uid))
        await session.execute(delete(WellnessProfile).where(WellnessProfile.uid == uid))
    await session.commit()
    await session.refresh(consent)
    return consent
