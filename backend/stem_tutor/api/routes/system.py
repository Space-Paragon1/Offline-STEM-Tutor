"""Health, tool listing and re-indexing."""

from __future__ import annotations

from typing import Annotated

from fastapi import APIRouter, HTTPException, Query, Response
from starlette.concurrency import run_in_threadpool

from stem_tutor import __version__
from stem_tutor.api.deps import ServicesDep
from stem_tutor.api.schemas import (
    HealthResponse,
    IndexStatus,
    IngestResponse,
    LLMStatus,
    ToolCallRequest,
    ToolCallResponse,
    ToolInfo,
)
from stem_tutor.tools.base import ToolError, ToolInputError, UnknownToolError, input_schema
from stem_tutor.tools.structures import draw_svg, rdkit_available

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
            docs_dir="" if t.settings.classroom else str(t.settings.docs_dir),
        ),
        tools=len(t.tools),
        code_runner=t.settings.enable_code_runner,
        classroom=t.settings.classroom,
    )


@router.get("/tools", response_model=list[ToolInfo])
def list_tools(services: ServicesDep) -> list[ToolInfo]:
    return [
        ToolInfo(
            name=tool.name,
            description=tool.description,
            subjects=sorted(tool.subjects),
            input_schema=input_schema(tool),
        )
        for tool in services.tutor.tools
    ]


@router.post(
    "/tools/{name}/call",
    response_model=ToolCallResponse,
    responses={404: {"description": "No such tool"}, 422: {"description": "Bad arguments"}},
)
def call_tool(name: str, body: ToolCallRequest, services: ServicesDep) -> ToolCallResponse:
    """Run a tool with typed arguments (see ``input_schema`` in ``GET /v1/tools``)."""
    try:
        result = services.tutor.tools.call(name, body.arguments)
    except UnknownToolError:
        raise HTTPException(404, f"No tool named {name!r}.") from None
    except ToolInputError as e:
        raise HTTPException(422, {"message": str(e), "errors": e.errors}) from None
    except ToolError as e:
        raise HTTPException(422, {"message": str(e), "errors": []}) from None
    return ToolCallResponse(tool=name, answer=result.answer, data=dict(result.data))


@router.get(
    "/structures.svg",
    response_class=Response,
    responses={200: {"content": {"image/svg+xml": {}}}, 404: {"description": "No RDKit"}},
)
def structure_drawing(smiles: Annotated[str, Query(min_length=1, max_length=300)]) -> Response:
    """The drawing used in the ``structure`` tool's answers."""
    if not rdkit_available():
        raise HTTPException(404, "To draw molecules, run: pip install 'stem-tutor[structures]'")
    try:
        svg = draw_svg(smiles)
    except ValueError as e:
        raise HTTPException(422, str(e)) from None
    # The SMILES is caller-supplied, so make sure the SVG can never run a script.
    headers = {
        "Content-Security-Policy": "default-src 'none'; style-src 'unsafe-inline'",
        "Cache-Control": "max-age=86400",
    }
    return Response(svg, media_type="image/svg+xml", headers=headers)


@router.post("/ingest", response_model=IngestResponse, tags=["documents"])
async def ingest(services: ServicesDep) -> IngestResponse:
    count = await run_in_threadpool(services.reindex)
    return IngestResponse(ok=True, chunks=count, docs_dir=str(services.library.docs_dir))
