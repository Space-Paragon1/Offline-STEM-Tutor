"""FastAPI dependencies: typed access to the services created at startup."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Annotated

from fastapi import Depends, HTTPException, Request

from stem_tutor.core.tutor import Tutor
from stem_tutor.learning import Learning, QuizWriter
from stem_tutor.learning.classroom import Classroom
from stem_tutor.models import ModelManager
from stem_tutor.storage.conversations import Conversation, ConversationStore
from stem_tutor.storage.documents import DocumentLibrary


@dataclass
class Services:
    tutor: Tutor
    conversations: ConversationStore
    library: DocumentLibrary
    learning: Learning
    writer: QuizWriter
    models: ModelManager
    classroom: Classroom | None = None

    def reindex(self) -> int:
        """Rebuild the search index from everything in the library."""
        s = self.tutor.settings
        return self.tutor.retriever.rebuild(self.library.folders, s.chunk_size, s.chunk_overlap)


def get_services(request: Request) -> Services:
    services: Services = request.app.state.services
    student: str | None = getattr(request.state, "student", None)
    if student is not None:  # set by ClassroomMiddleware
        from stem_tutor.api.classroom import services_for

        return services_for(services, student)
    return services


ServicesDep = Annotated[Services, Depends(get_services)]


def require_conversation(services: Services, conversation_id: str) -> Conversation:
    conv = services.conversations.get(conversation_id)
    if conv is None:
        raise HTTPException(status_code=404, detail="Conversation not found")
    return conv
