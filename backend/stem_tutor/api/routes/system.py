"""Health, tool listing and re-indexing."""

from __future__ import annotations

from fastapi import APIRouter
from starlette.concurrency import run_in_threadpool

from stem_tutor import __version__
from stem_tutor.api.deps import ServicesDep
from stem_tutor.api.schemas import HealthResponse, IndexStatus, IngestResponse, LLMStatus, ToolInfo

router = APIRouter(tags=["system"])


@router.get("/health", response_model=HealthResponse)
def health(services: ServicesDep) -> HealthResponse:
    t = services.tutor
    return HealthResponse(
        ok=True,
        version=__version__,
        llm=LLMStatus(
            provider=t.llm.name,
            ready=t.llm.is_ready,
            error=t.llm.error,
            model=t.llm.model_name,
        ),
        index=IndexStatus(
            chunks=len(t.retriever.chunks),
            documents=len({c.source for c in t.retriever.chunks}),
            vectors=t.retriever.has_vectors,
            docs_dir=str(t.settings.docs_dir),
        ),
        tools=len(t.tools),
    )


@router.get("/tools", response_model=list[ToolInfo])
def list_tools(services: ServicesDep) -> list[ToolInfo]:
    return [
        ToolInfo(name=tool.name, description=tool.description, subjects=sorted(tool.subjects))
        for tool in services.tutor.tools
    ]


@router.post("/ingest", response_model=IngestResponse, tags=["documents"])
async def ingest(services: ServicesDep) -> IngestResponse:
    s = services.tutor.settings
    count = await run_in_threadpool(
        services.tutor.retriever.rebuild, s.docs_dir, s.chunk_size, s.chunk_overlap
    )
    return IngestResponse(ok=True, chunks=count, docs_dir=str(s.docs_dir))
