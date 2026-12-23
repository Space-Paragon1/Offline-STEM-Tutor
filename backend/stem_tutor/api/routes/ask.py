"""Asking questions, in one response or streamed as Server-Sent Events."""

from __future__ import annotations

import asyncio
import json
import logging
import threading
from collections.abc import AsyncIterator, Generator
from contextlib import closing
from dataclasses import asdict
from typing import Any

from fastapi import APIRouter
from fastapi.responses import StreamingResponse

from stem_tutor.api.deps import Services, ServicesDep, require_conversation
from stem_tutor.api.schemas import AskRequest, AskResponse, CitationOut
from stem_tutor.core.tutoring import TutoringState
from stem_tutor.core.types import (
    Citation,
    DoneEvent,
    ErrorEvent,
    Message,
    StartEvent,
    TokenEvent,
    TutorEvent,
)

log = logging.getLogger(__name__)
router = APIRouter(tags=["tutor"])

STOPPED_NOTE = "\n\n*(stopped)*"


def _history(services: Services, req: AskRequest) -> list[Message]:
    if req.conversation_id is not None:
        require_conversation(services, req.conversation_id)
        limit = services.tutor.settings.history_turns
        return services.conversations.history(req.conversation_id, limit)
    return [Message(role=h.role, content=h.content) for h in req.history]


def _tutoring(services: Services, req: AskRequest) -> TutoringState | None:
    if req.conversation_id is None:
        return None
    return services.conversations.tutoring(req.conversation_id)


def _save(
    services: Services,
    req: AskRequest,
    answer: str,
    route: str,
    citations: list[Citation],
    latency_ms: float,
    tutoring: TutoringState | None,
) -> None:
    if req.conversation_id is None:
        return
    store = services.conversations
    store.add_exchange(
        req.conversation_id, req.question, answer, route, citations, latency_ms, tutoring
    )
    store.update(req.conversation_id, subject=req.subject, mode=req.mode)


@router.post("/ask", response_model=AskResponse)
def ask(req: AskRequest, services: ServicesDep) -> AskResponse:
    history = _history(services, req)
    state = _tutoring(services, req)
    result = services.tutor.ask(req.question, req.subject, req.mode, history, state)
    _save(
        services,
        req,
        result.answer,
        result.route,
        result.citations,
        result.latency_ms,
        result.tutoring,
    )
    return AskResponse(
        answer=result.answer,
        route=result.route,
        citations=[CitationOut(**asdict(c)) for c in result.citations],
        latency_ms=result.latency_ms,
        trace_id=result.trace_id,
        conversation_id=req.conversation_id,
        suggested_subject=result.suggested_subject,
    )


def _sse(event: str, data: dict[str, Any]) -> str:
    return f"event: {event}\ndata: {json.dumps(data, ensure_ascii=False)}\n\n"


def _encode(event: TutorEvent, conversation_id: str | None) -> str:
    if isinstance(event, TokenEvent):
        return _sse("token", {"text": event.text})
    if isinstance(event, StartEvent):
        return _sse(
            "start",
            {
                "route": event.route,
                "citations": [asdict(c) for c in event.citations],
                "conversation_id": conversation_id,
                "suggested_subject": event.suggested_subject,
            },
        )
    if isinstance(event, ErrorEvent):
        return _sse("error", {"message": event.message})
    return _sse(
        "done",
        {
            "answer": event.answer,
            "route": event.route,
            "latency_ms": event.latency_ms,
            "trace_id": event.trace_id,
            "conversation_id": conversation_id,
        },
    )


@router.post(
    "/ask/stream",
    response_class=StreamingResponse,
    responses={200: {"content": {"text/event-stream": {}}}},
)
async def ask_stream(req: AskRequest, services: ServicesDep) -> StreamingResponse:
    """Stream the answer as Server-Sent Events: ``start``, ``token``…, ``done``.

    If the client disconnects (the user pressed Stop), generation stops after
    the current token and the model is released. A partial answer is still saved
    to the conversation, marked as stopped.
    """
    history = _history(services, req)  # validates conversation_id before streaming starts
    state = _tutoring(services, req)

    def run(stop: threading.Event) -> Generator[TutorEvent, None, None]:
        """Runs in a worker thread. Saves the exchange when it finishes or is stopped."""
        citations: list[Citation] = []
        step: TutoringState | None = None
        parts: list[str] = []
        answer = services.tutor.stream(req.question, req.subject, req.mode, history, state)
        with closing(answer) as events:
            for event in events:
                if isinstance(event, StartEvent):
                    citations, step = event.citations, event.tutoring
                elif isinstance(event, TokenEvent):
                    parts.append(event.text)
                elif isinstance(event, DoneEvent):
                    _save(
                        services,
                        req,
                        event.answer,
                        event.route,
                        citations,
                        event.latency_ms,
                        step,
                    )
                if stop.is_set():
                    if parts and not isinstance(event, DoneEvent):
                        partial = "".join(parts).strip() + STOPPED_NOTE
                        _save(services, req, partial, "stopped", citations, 0.0, step)
                    return
                yield event

    async def body() -> AsyncIterator[str]:
        loop = asyncio.get_running_loop()
        queue: asyncio.Queue[TutorEvent | Exception | None] = asyncio.Queue()
        stop = threading.Event()

        def put(item: TutorEvent | Exception | None) -> None:
            try:
                loop.call_soon_threadsafe(queue.put_nowait, item)
            except RuntimeError:  # event loop already closed
                stop.set()

        def produce() -> None:
            try:
                for event in run(stop):
                    put(event)
            except Exception as e:
                log.exception("Streaming answer failed")
                put(e)
            finally:
                put(None)

        threading.Thread(target=produce, name="tutor-stream", daemon=True).start()
        try:
            while (item := await queue.get()) is not None:
                if isinstance(item, Exception):
                    yield _sse("error", {"message": "Internal error while generating."})
                    break
                yield _encode(item, req.conversation_id)
        finally:
            stop.set()  # client went away or we finished: let the worker wind down

    return StreamingResponse(
        body(),
        media_type="text/event-stream",
        headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"},
    )
