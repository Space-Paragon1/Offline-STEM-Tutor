"""Saved conversations: list, create, read, rename, delete, export."""

from __future__ import annotations

from dataclasses import asdict

from fastapi import APIRouter, Response
from fastapi.responses import PlainTextResponse

from stem_tutor.api.deps import ServicesDep, require_conversation
from stem_tutor.api.schemas import (
    ConversationCreate,
    ConversationDetail,
    ConversationOut,
    ConversationUpdate,
    MessageOut,
)
from stem_tutor.storage.conversations import DEFAULT_TITLE

router = APIRouter(prefix="/conversations", tags=["conversations"])


@router.get("", response_model=list[ConversationOut])
def list_conversations(services: ServicesDep, limit: int = 100) -> list[ConversationOut]:
    return [ConversationOut(**asdict(c)) for c in services.conversations.recent(limit)]


@router.post("", response_model=ConversationOut, status_code=201)
def create_conversation(body: ConversationCreate, services: ServicesDep) -> ConversationOut:
    conv = services.conversations.create(body.subject, body.mode, body.title or DEFAULT_TITLE)
    return ConversationOut(**asdict(conv))


@router.get("/{conversation_id}", response_model=ConversationDetail)
def get_conversation(conversation_id: str, services: ServicesDep) -> ConversationDetail:
    conv = require_conversation(services, conversation_id)
    messages = [MessageOut(**asdict(m)) for m in services.conversations.messages(conv.id)]
    return ConversationDetail(**asdict(conv), messages=messages)


@router.patch("/{conversation_id}", response_model=ConversationOut)
def update_conversation(
    conversation_id: str, body: ConversationUpdate, services: ServicesDep
) -> ConversationOut:
    require_conversation(services, conversation_id)
    conv = services.conversations.update(
        conversation_id, title=body.title, subject=body.subject, mode=body.mode
    )
    assert conv is not None
    return ConversationOut(**asdict(conv))


@router.delete("/{conversation_id}", status_code=204)
def delete_conversation(conversation_id: str, services: ServicesDep) -> Response:
    require_conversation(services, conversation_id)
    services.conversations.delete(conversation_id)
    return Response(status_code=204)


@router.get(
    "/{conversation_id}/export",
    response_class=PlainTextResponse,
    responses={200: {"content": {"text/markdown": {}}}},
)
def export_conversation(conversation_id: str, services: ServicesDep) -> PlainTextResponse:
    conv = require_conversation(services, conversation_id)
    markdown = services.conversations.export_markdown(conv.id) or ""
    filename = "".join(ch if ch.isalnum() or ch in "-_ " else "_" for ch in conv.title).strip()
    return PlainTextResponse(
        markdown,
        media_type="text/markdown; charset=utf-8",
        headers={"Content-Disposition": f'attachment; filename="{filename or "chat"}.md"'},
    )
