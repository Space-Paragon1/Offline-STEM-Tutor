"""Recent traces, for the app's debug panel. They are kept in memory only."""

from __future__ import annotations

from typing import Any

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, ConfigDict

from stem_tutor.api.deps import ServicesDep

router = APIRouter(prefix="/traces", tags=["traces"])


class SpanOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    name: str
    start_ms: float
    duration_ms: float
    attributes: dict[str, Any]


class TraceSummary(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: str
    started_at: float
    duration_ms: float
    attributes: dict[str, Any]


class TraceOut(TraceSummary):
    spans: list[SpanOut]


@router.get("", response_model=list[TraceSummary])
def list_traces(services: ServicesDep) -> list[TraceSummary]:
    """The newest traces first, without their spans."""
    return [TraceSummary.model_validate(t) for t in services.tutor.tracing.recent()]


@router.get("/{trace_id}", response_model=TraceOut)
def get_trace(trace_id: str, services: ServicesDep) -> TraceOut:
    trace = services.tutor.tracing.get(trace_id)
    if trace is None:
        raise HTTPException(404, "That trace is no longer kept.")
    return TraceOut.model_validate(trace)
