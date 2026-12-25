"""Genie conversational AI REST endpoints."""

from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

from app.api.deps import get_current_user
from app.db import get_db
from app.models import User
from app.schemas import (
    ConversationSummaryResponse,
    GenieChatRequest,
    GenieChatResponse,
    GenieMessageResponse,
)
from app.services import genie_agent

router = APIRouter(prefix="/genie", tags=["genie"])


@router.get("/conversations", response_model=list[ConversationSummaryResponse])
def list_my_conversations(
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> list[ConversationSummaryResponse]:
    convs = genie_agent.list_conversations(db, user)
    return [
        ConversationSummaryResponse(
            id=c.id,
            title=c.title,
            created_at=c.created_at,
            updated_at=c.updated_at,
        )
        for c in convs
    ]


@router.get("/conversations/{conversation_id}", response_model=ConversationSummaryResponse)
def get_my_conversation(
    conversation_id: str,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> ConversationSummaryResponse:
    c = genie_agent.get_conversation(db, user, conversation_id)
    return ConversationSummaryResponse(
        id=c.id,
        title=c.title,
        created_at=c.created_at,
        updated_at=c.updated_at,
        messages=[
            GenieMessageResponse(
                id=m.id,
                role=m.role,
                content=m.content,
                tool_events=m.tool_events,
                created_at=m.created_at,
            )
            for m in c.messages
        ],
    )


@router.post("/chat", response_model=GenieChatResponse)
def chat_with_genie(
    req: GenieChatRequest,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> GenieChatResponse:
    out = genie_agent.chat(db, user, message=req.message, conversation_id=req.conversation_id)
    return GenieChatResponse(**out)
