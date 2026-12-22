"""The model manager: list, download, switch and delete local models."""

from __future__ import annotations

from dataclasses import asdict

from fastapi import APIRouter, HTTPException

from stem_tutor.api.deps import Services, ServicesDep
from stem_tutor.api.schemas import (
    ActivateRequest,
    DownloadOut,
    DownloadRequest,
    ModelOut,
    ModelsOut,
)
from stem_tutor.models import ModelError

router = APIRouter(prefix="/models", tags=["models"])


def _overview(services: Services) -> ModelsOut:
    m = services.models
    return ModelsOut(
        provider=m.llm.name,
        can_download=m.can_download,
        can_switch=m.can_switch,
        runtime_installed=m.runtime_installed,
        ram_gb=round(m.ram_gb, 1) if m.ram_gb else None,
        models_dir=str(m.models_dir),
        models=[ModelOut(**asdict(info)) for info in m.models()],
        download=DownloadOut(**asdict(m.download)) if m.download else None,
    )


@router.get("", response_model=ModelsOut)
def list_models(services: ServicesDep) -> ModelsOut:
    return _overview(services)


@router.post("/download", response_model=ModelsOut, status_code=202)
def start_download(body: DownloadRequest, services: ServicesDep) -> ModelsOut:
    """Start (or continue) a download. Poll ``GET /v1/models`` for progress."""
    try:
        services.models.start_download(body.id)
    except ModelError as e:
        raise HTTPException(status_code=409, detail=str(e)) from e
    return _overview(services)


@router.delete("/download", response_model=ModelsOut)
def cancel_download(services: ServicesDep) -> ModelsOut:
    """Stop the running download. What has arrived is kept, so it can continue later."""
    services.models.cancel_download()
    services.models.wait(timeout=2)
    return _overview(services)


@router.post("/activate", response_model=ModelsOut)
def activate_model(body: ActivateRequest, services: ServicesDep) -> ModelsOut:
    """Switch to an installed model. It loads in the background: see ``GET /v1/health``."""
    try:
        services.models.activate(body.filename)
    except ModelError as e:
        raise HTTPException(status_code=409, detail=str(e)) from e
    return _overview(services)


@router.delete("/{filename}", response_model=ModelsOut)
def delete_model(filename: str, services: ServicesDep) -> ModelsOut:
    try:
        services.models.delete(filename)
    except ModelError as e:
        raise HTTPException(status_code=409, detail=str(e)) from e
    return _overview(services)
