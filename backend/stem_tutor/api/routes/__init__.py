"""HTTP routes, versioned under ``/v1``."""

from fastapi import APIRouter

from stem_tutor.api.routes import ask, conversations, documents, learning, system

router = APIRouter(prefix="/v1")
router.include_router(system.router)
router.include_router(ask.router)
router.include_router(conversations.router)
router.include_router(documents.router)
router.include_router(learning.router)

__all__ = ["router"]
