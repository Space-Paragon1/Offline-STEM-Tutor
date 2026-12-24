"""HTTP routes, versioned under ``/v1``."""

from fastapi import APIRouter

from stem_tutor.api.routes import (
    ask,
    classroom,
    conversations,
    documents,
    learning,
    models,
    run,
    system,
    traces,
)

router = APIRouter(prefix="/v1")
router.include_router(system.router)
router.include_router(ask.router)
router.include_router(conversations.router)
router.include_router(documents.router)
router.include_router(learning.router)
router.include_router(classroom.router)
router.include_router(models.router)
router.include_router(run.router)
router.include_router(traces.router)

__all__ = ["router"]
