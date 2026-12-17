"""HTTP routes, versioned under ``/v1``."""

from __future__ import annotations

from fastapi import APIRouter, Request
from starlette.concurrency import run_in_threadpool

from stem_tutor import __version__
from stem_tutor.api.schemas import (
    AskRequest,
    AskResponse,
    CitationOut,
    HealthResponse,
    IndexStatus,
    IngestResponse,
    LLMStatus,
    ToolInfo,
)
from stem_tutor.core.tutor import Tutor
from stem_tutor.core.types import Message

router = APIRouter(prefix="/v1")


def _tutor(request: Request) -> Tutor:
    tutor: Tutor = request.app.state.tutor
    return tutor


@router.get("/health", response_model=HealthResponse, tags=["system"])
def health(request: Request) -> HealthResponse:
    t = _tutor(request)
    model_path = getattr(t.llm, "model_path", None)
    return HealthResponse(
        ok=True,
        version=__version__,
        llm=LLMStatus(
            provider=t.llm.name,
            ready=t.llm.is_ready,
            error=t.llm.error,
            model_path=str(model_path) if model_path else None,
        ),
        index=IndexStatus(
            chunks=len(t.retriever.chunks),
            vectors=t.retriever.has_vectors,
            docs_dir=str(t.settings.docs_dir),
        ),
        tools=len(t.tools),
    )


@router.get("/tools", response_model=list[ToolInfo], tags=["system"])
def list_tools(request: Request) -> list[ToolInfo]:
    return [
        ToolInfo(name=tool.name, description=tool.description, subjects=sorted(tool.subjects))
        for tool in _tutor(request).tools
    ]


@router.post("/ingest", response_model=IngestResponse, tags=["knowledge"])
async def ingest(request: Request) -> IngestResponse:
    t = _tutor(request)
    s = t.settings
    count = await run_in_threadpool(t.retriever.rebuild, s.docs_dir, s.chunk_size, s.chunk_overlap)
    return IngestResponse(ok=True, chunks=count, docs_dir=str(s.docs_dir))


@router.post("/ask", response_model=AskResponse, tags=["tutor"])
def ask(req: AskRequest, request: Request) -> AskResponse:
    history = [Message(role=h.role, content=h.content) for h in req.history]
    result = _tutor(request).ask(req.question, req.subject, req.mode, history)
    return AskResponse(
        answer=result.answer,
        route=result.route,
        citations=[CitationOut(**c.__dict__) for c in result.citations],
        latency_ms=result.latency_ms,
    )
