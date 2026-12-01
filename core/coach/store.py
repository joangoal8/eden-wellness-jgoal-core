"""
Coach conversations in the database: only the text of each turn, never tool results or shared diary entries.
With the Managed Agent, its session (on Anthropic's platform) holds the full turns: see agent_session_id.
"""
from datetime import datetime
from uuid import UUID

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from core.models.chat import ChatMessage, Conversation

# A conversation is listed under its first message, cut to this length
TITLE_CHARS = 80


def title_of(message: str) -> str:
    return message if len(message) <= TITLE_CHARS else message[:TITLE_CHARS - 1].rstrip() + "…"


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

    async def open(self, user_id: str, conversation_id: str) -> None:
        """A new conversation, listed from now on: its title comes with the first turn stored."""
        self.session.add(Conversation(id=UUID(conversation_id), user_id=user_id))
        await self.session.commit()

    async def append(self, user_id: str, conversation_id: str, turns: list[dict]) -> None:
        key = UUID(conversation_id)
        conversation = await self.session.get(Conversation, key)
        if conversation is None:
            conversation = Conversation(id=key, user_id=user_id)
            self.session.add(conversation)
        if conversation.title is None:
            conversation.title = next((title_of(turn["text"]) for turn in turns if turn["role"] == "user"), None)
        for turn in turns:
            self.session.add(ChatMessage(conversation_id=key, role=turn["role"], content=turn["text"]))
        conversation.updated_at = datetime.utcnow()
        await self.session.commit()

    async def sessions(self, user_id: str, limit: int, offset: int) -> tuple[list[Conversation], bool]:
        """The person's conversations, the most recently used first, and whether more follow."""
        result = await self.session.execute(
            select(Conversation)
            .where(Conversation.user_id == user_id)
            .order_by(Conversation.updated_at.desc(), Conversation.id)
            .limit(limit + 1)
            .offset(offset)
        )
        rows = list(result.scalars().all())
        return rows[:limit], len(rows) > limit

    async def transcript(self, user_id: str, conversation_id: str) -> tuple[Conversation, list[ChatMessage]] | None:
        """The conversation and its turns in order; None when it is not the person's."""
        conversation = await self.session.get(Conversation, UUID(conversation_id))
        if conversation is None or conversation.user_id != user_id:
            return None
        result = await self.session.execute(
            select(ChatMessage).where(ChatMessage.conversation_id == conversation.id).order_by(ChatMessage.created_at)
        )
        return conversation, list(result.scalars().all())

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
