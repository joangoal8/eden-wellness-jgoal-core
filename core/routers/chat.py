"""
Chat SSE Router - AI chat endpoint with Server-Sent Events streaming.
"""
import json
from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, HTTPException, status
from fastapi.responses import StreamingResponse
from pydantic import BaseModel, Field
from sse_starlette.sse import EventSourceResponse

from core.services.langchain_agent import GoalyticsAgent
from core.utils.dependencies import CurrentUser, DBSession


router = APIRouter(prefix="/api", tags=["ai-chat"])


class ChatRequest(BaseModel):
    """
    Request schema for chat endpoint.
    
    Simplified for "State of the Art" UX:
    - User only provides message and optional conversation_id
    - Provider is configured on server (transparent to user)
    - History is managed by server persistence
    """
    message: str = Field(..., min_length=1, max_length=4000)
    conversation_id: UUID | None = Field(None, description="Optional conversation ID for continuity")


@router.post("/chat_sse")
@router.post("/chat_sse")
async def chat_sse(
    request: ChatRequest,
    user: CurrentUser,
    session: DBSession,  # Added DB session
):
    """
    AI Chat endpoint with Server-Sent Events streaming.
    
    Fully persistent conversational AI:
    1. Loads/Creates conversation history from DB
    2. Streams response from LangGraph agent
    3. Saves new messages to DB
    """
    from datetime import datetime
    from sqlalchemy import select
    from core.models.chat import Conversation, ChatMessage
    from core.ai.base import get_agent
    
    # 1. Manage Conversation Context
    conversation_id = request.conversation_id
    history = []
    
    if conversation_id:
        # Load existing conversation
        result = await session.execute(
            select(Conversation).where(
                Conversation.id == conversation_id,
                Conversation.user_id == user["uid"]
            )
        )
        conversation = result.scalar_one_or_none()
        if not conversation:
            raise HTTPException(status_code=404, detail="Conversation not found")
            
        # Load history
        # (This is a simplified load; for production, consider limit/pagination)
        await session.refresh(conversation, attribute_names=["messages"])
        # Sort by creation time to ensure order
        sorted_messages = sorted(conversation.messages, key=lambda m: m.created_at)
        history = [{"role": m.role, "content": m.content} for m in sorted_messages]
        
    else:
        # Create new conversation
        conversation = Conversation(
            user_id=user["uid"],
            title=request.message[:50] + "..." # simple title generation
        )
        session.add(conversation)
        await session.commit()
        await session.refresh(conversation)
        conversation_id = conversation.id
    
    # Save User Message
    user_msg_db = ChatMessage(
        conversation_id=conversation_id,
        role="user",
        content=request.message
    )
    session.add(user_msg_db)
    await session.commit()
    
    async def event_generator():
        try:
            # Yield session event immediately so client knows the ID
            yield {
                "event": "session",
                "data": json.dumps({"conversation_id": str(conversation_id)})
            }
            
            # Get agent via Factory (model agnostic)
            agent = get_agent("langchain") # Uses default provider from settings
            
            full_response_text = ""
            
            # Stream events
            async for event in agent.stream(
                message=request.message,
                session_id=str(conversation_id), # Passing ID for tracking
                history=history,
            ):
                event_type = event.get("event", "message")
                event_data = event.get("data", {})
                
                # Accumulate text for saving
                if event_type == "chunk":
                    text = event_data.get("text", "")
                    full_response_text += text
                
                yield {
                    "event": event_type,
                    "data": json.dumps(event_data),
                }
            
            # Save Assistant Response
            if full_response_text:
                ai_msg_db = ChatMessage(
                    conversation_id=conversation_id,
                    role="assistant",
                    content=full_response_text
                )
                session.add(ai_msg_db)
                await session.commit()
                
        except Exception as e:
            yield {
                "event": "error",
                "data": json.dumps({"error": str(e), "type": "internal_error"}),
            }

    return EventSourceResponse(event_generator())


@router.get("/chat_sse/health")
async def chat_health():
    """Health check for AI chat service."""
    return {
        "status": "ok",
        "service": "ai-chat",
        "supported_providers": ["openai", "anthropic", "gemini"],
    }
