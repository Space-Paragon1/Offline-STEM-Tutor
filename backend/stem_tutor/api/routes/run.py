"""Running students' Python programs."""

from __future__ import annotations

from fastapi import APIRouter, HTTPException
from starlette.concurrency import run_in_threadpool

from stem_tutor.api.deps import ServicesDep
from stem_tutor.api.schemas import PythonErrorOut, RunRequest, RunResponse
from stem_tutor.runner import explain, run_python

router = APIRouter(tags=["code"])


@router.post("/run", response_model=RunResponse, responses={403: {"description": "Disabled"}})
async def run(body: RunRequest, services: ServicesDep) -> RunResponse:
    """Run Python in a separate, restricted process and explain any error."""
    settings = services.tutor.settings
    if not settings.enable_code_runner:
        raise HTTPException(403, "The code runner is turned off (STEM_TUTOR_ENABLE_CODE_RUNNER).")
    limits = settings.run_limits
    result = await run_in_threadpool(run_python, body.code, body.stdin, limits)
    err = result.error
    return RunResponse(
        status=result.status,
        stdout=result.stdout,
        stderr=result.stderr,
        exit_code=result.exit_code,
        duration_ms=result.duration_ms,
        truncated=result.truncated,
        error=PythonErrorOut(type=err.type, message=err.message, line=err.line) if err else None,
        explanation=explain(result, body.code, limits),
    )
