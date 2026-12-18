"""FastAPI dependencies: typed access to the services created at startup."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Annotated

from fastapi import Depends, HTTPException, Request

from stem_tutor.core.tutor import Tutor
from stem_tutor.learning import Learning
from stem_tutor.storage.conversations import Conversation, ConversationStore
from stem_tutor.storage.documents import DocumentLibrary


@dataclass
class Services:
    tutor: Tutor
    conversations: ConversationStore
    library: DocumentLibrary
    learning: Learning


def get_services(request: Request) -> Services:
    services: Services = request.app.state.services
    return services


ServicesDep = Annotated[Services, Depends(get_services)]


def require_conversation(services: Services, conversation_id: str) -> Conversation:
    conv = services.conversations.get(conversation_id)
    if conv is None:
        raise HTTPException(status_code=404, detail="Conversation not found")
    return conv
