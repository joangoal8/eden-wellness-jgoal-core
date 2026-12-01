"""
Coach conversations in the database: only the text of each turn, never tool results or shared diary entries.
With the Managed Agent, its session (on Anthropic's platform) holds the full turns: see agent_session_id.
"""
from datetime import datetime
from uuid import UUID

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from core.models.chat import ChatMessage, Conversation


class DatabaseConversationStore:
    def __init__(self, session: AsyncSession):
        self.session = session

    async def owner(self, conversation_id: str) -> str | None:
        conversation = await self.session.get(Conversation, UUID(conversation_id))
        return conversation.user_id if conversation else None

    async def recent(self, user_id: str, conversation_id: str, limit: int) -> list[dict]:
        result = await self.session.execute(
            select(ChatMessage)
            .join(Conversation, ChatMessage.conversation_id == Conversation.id)
            .where(Conversation.user_id == user_id, Conversation.id == UUID(conversation_id))
            .order_by(ChatMessage.created_at.desc())
            .limit(limit)
        )
        turns = [{"role": m.role, "text": m.content} for m in reversed(result.scalars().all())]
        # The API requires the history to start with a user turn
        first_user = next((i for i, turn in enumerate(turns) if turn["role"] == "user"), None)
        return [] if first_user is None else turns[first_user:]

    async def append(self, user_id: str, conversation_id: str, turns: list[dict]) -> None:
        key = UUID(conversation_id)
        if not await self.session.get(Conversation, key):
            self.session.add(Conversation(id=key, user_id=user_id))
        for turn in turns:
            self.session.add(ChatMessage(conversation_id=key, role=turn["role"], content=turn["text"]))
        await self.session.commit()

    async def count_user_messages_since(self, user_id: str, since: datetime) -> int:
        result = await self.session.execute(
            select(func.count())
            .select_from(ChatMessage)
            .join(Conversation, ChatMessage.conversation_id == Conversation.id)
            .where(Conversation.user_id == user_id, ChatMessage.role == "user", ChatMessage.created_at >= since)
        )
        return result.scalar_one()

    async def agent_session(self, user_id: str, conversation_id: str) -> str | None:
        conversation = await self.session.get(Conversation, UUID(conversation_id))
        return conversation.agent_session_id if conversation and conversation.user_id == user_id else None

    async def link_agent_session(self, user_id: str, conversation_id: str, agent_session_id: str) -> None:
        key = UUID(conversation_id)
        conversation = await self.session.get(Conversation, key)
        if conversation is None:
            conversation = Conversation(id=key, user_id=user_id)
            self.session.add(conversation)
        conversation.agent_session_id = agent_session_id
        await self.session.commit()

    async def agent_sessions_of(self, user_id: str) -> list[str]:
        result = await self.session.execute(
            select(Conversation.agent_session_id).where(Conversation.user_id == user_id, Conversation.agent_session_id.is_not(None))
        )
        return list(result.scalars().all())
