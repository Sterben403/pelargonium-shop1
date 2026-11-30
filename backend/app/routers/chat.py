from typing import Literal

from fastapi import APIRouter, Depends, HTTPException, status
from fastapi.responses import StreamingResponse
from pydantic import BaseModel, Field, field_validator
from sqlalchemy import select
from sqlalchemy.orm import Session

from .. import ai_chat, config
from ..db import get_db
from ..models import Variety

router = APIRouter(prefix="/api/chat", tags=["chat"])


class ChatStatus(BaseModel):
    enabled: bool
    ready: bool


class ChatMessage(BaseModel):
    role: Literal["user", "assistant"]
    content: str = Field(min_length=1, max_length=4000)


class ChatIn(BaseModel):
    messages: list[ChatMessage] = Field(min_length=1, max_length=40)

    @field_validator("messages")
    @classmethod
    def last_is_from_user(cls, messages: list[ChatMessage]) -> list[ChatMessage]:
        if messages[-1].role != "user" or not messages[-1].content.strip():
            raise ValueError("the last message must be a non-empty question from the user")
        return messages


@router.get("/status", response_model=ChatStatus)
def chat_status():
    """The widget shows the chat button only when the model is ready."""
    return ChatStatus(enabled=config.AI_CHAT_ENABLED, ready=ai_chat.model_ready())


@router.post("", response_class=StreamingResponse,
             responses={503: {"description": "the assistant is off, busy or the model is unreachable"}})
def chat(data: ChatIn, db: Session = Depends(get_db)):
    """Answer of the care assistant, streamed as plain text while the model writes it."""
    varieties = list(db.scalars(select(Variety).where(Variety.is_active.is_(True)).order_by(Variety.id)))
    try:
        pieces = ai_chat.answer([m.model_dump() for m in data.messages], varieties)
    except ai_chat.AIChatError as exc:
        code = "assistant_busy" if str(exc) == "busy" else "assistant_unavailable"
        raise HTTPException(status.HTTP_503_SERVICE_UNAVAILABLE, detail={"code": code}) from exc
    return StreamingResponse(pieces, media_type="text/plain; charset=utf-8",
                             headers={"Cache-Control": "no-store", "X-Accel-Buffering": "no"})
