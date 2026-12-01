"""Account service: data export and deletion (GDPR arts. 15, 17 and 20)."""
from datetime import datetime
from typing import Any

from sqlalchemy import delete, select
from sqlalchemy.ext.asyncio import AsyncSession

from core.coach.managed_agent.session_handler import delete_agent_sessions
from core.coach.store import DatabaseConversationStore
from core.models.chat import ChatMessage, Conversation
from core.models.plan import PlanWeek
from core.models.state import UserStateDocument
from core.models.user import UserProfile
from core.models.wellness import Consent, WellnessProfile


def _row(model: Any, exclude: set[str] | None = None) -> dict[str, Any]:
    return model.model_dump(mode="json", exclude=exclude)


async def export_account_data(session: AsyncSession, uid: str, email: str | None) -> dict[str, Any]:
    """Everything Eden stores about a user, as JSON."""
    profile = await session.get(UserProfile, uid)
    wellness = await session.get(WellnessProfile, uid)
    state = await session.get(UserStateDocument, uid)
    consents = await session.execute(
        select(Consent).where(Consent.user_id == uid).order_by(Consent.created_at)
    )
    plans = await session.execute(
        select(PlanWeek).where(PlanWeek.user_id == uid).order_by(PlanWeek.week_start)
    )
    conversations = await session.execute(
        select(Conversation).where(Conversation.user_id == uid).order_by(Conversation.created_at)
    )

    conversation_data = []
    for conversation in conversations.scalars().all():
        messages = await session.execute(
            select(ChatMessage)
            .where(ChatMessage.conversation_id == conversation.id)
            .order_by(ChatMessage.created_at)
        )
        conversation_data.append({
            **_row(conversation),
            "messages": [_row(m, exclude={"conversation_id"}) for m in messages.scalars().all()],
        })

    return {
        "exported_at": datetime.utcnow().isoformat(),
        "account": {"uid": uid, "email": email},
        "profile": _row(profile) if profile else None,
        "wellness_profile": _row(wellness) if wellness else None,
        "state": state.state if state else None,
        "consents": [_row(c) for c in consents.scalars().all()],
        "plans": [_row(p) for p in plans.scalars().all()],
        "conversations": conversation_data,
    }


async def delete_coach_sessions(session: AsyncSession, uid: str) -> None:
    """
    The coach's Managed Agents sessions, which hold its conversations on Anthropic's platform. Before the data:
    the conversation rows are the only record of them. Raises anthropic.AnthropicError when one is not deleted.
    """
    await delete_agent_sessions(await DatabaseConversationStore(session).agent_sessions_of(uid))


async def delete_account_data(session: AsyncSession, uid: str) -> None:
    """Delete every Eden row for a user, children first. Idempotent."""
    conversation_ids = select(Conversation.id).where(Conversation.user_id == uid)
    await session.execute(delete(ChatMessage).where(ChatMessage.conversation_id.in_(conversation_ids)))
    await session.execute(delete(Conversation).where(Conversation.user_id == uid))
    await session.execute(delete(UserStateDocument).where(UserStateDocument.uid == uid))
    await session.execute(delete(PlanWeek).where(PlanWeek.user_id == uid))
    await session.execute(delete(WellnessProfile).where(WellnessProfile.uid == uid))
    await session.execute(delete(Consent).where(Consent.user_id == uid))
    await session.execute(delete(UserProfile).where(UserProfile.uid == uid))
    await session.commit()
