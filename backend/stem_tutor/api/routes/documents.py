"""The document library: upload, list, delete and open the files retrieval searches."""

from __future__ import annotations

from collections import Counter
from dataclasses import asdict

from fastapi import APIRouter, HTTPException, UploadFile
from fastapi.responses import FileResponse
from starlette.concurrency import run_in_threadpool

from stem_tutor.api.deps import Services, ServicesDep
from stem_tutor.api.schemas import (
    DocumentOut,
    DocumentsChanged,
    DocumentUpdate,
    IndexProgressOut,
)
from stem_tutor.storage.documents import DocumentError

router = APIRouter(prefix="/documents", tags=["documents"])

_MEDIA_TYPES = {"pdf": "application/pdf", "md": "text/markdown", "txt": "text/plain"}


def _documents(services: Services) -> list[DocumentOut]:
    retriever = services.tutor.retriever
    chunks = Counter(c.source for c in retriever.chunks)
    return [
        DocumentOut(
            **asdict(d), chunks=chunks.get(d.name, 0), enabled=d.name not in retriever.disabled
        )
        for d in services.library.documents()
    ]


async def _reindex(services: Services) -> DocumentsChanged:
    count = await run_in_threadpool(services.reindex)
    return DocumentsChanged(documents=_documents(services), chunks=count)


@router.get("", response_model=list[DocumentOut])
def list_documents(services: ServicesDep) -> list[DocumentOut]:
    return _documents(services)


@router.post("", response_model=DocumentsChanged, status_code=201)
async def upload_documents(files: list[UploadFile], services: ServicesDep) -> DocumentsChanged:
    """Add PDF, Markdown or text files, then re-index so they are searchable at once."""
    for upload in files:
        try:
            await run_in_threadpool(services.library.save, upload.filename or "", upload.file)
        except DocumentError as e:
            raise HTTPException(status_code=400, detail=str(e)) from e
        finally:
            await upload.close()
    return await _reindex(services)


@router.get("/progress", response_model=IndexProgressOut)
def index_progress(services: ServicesDep) -> IndexProgressOut:
    """How far a running re-index has got (poll this while an upload is in flight)."""
    p = services.tutor.retriever.progress
    return (
        IndexProgressOut(active=False) if p is None else IndexProgressOut(active=True, **asdict(p))
    )


@router.patch("/{name}", response_model=DocumentOut)
def update_document(name: str, body: DocumentUpdate, services: ServicesDep) -> DocumentOut:
    """Switch a document on or off for search, without deleting it."""
    if services.library.path_for(name) is None:
        raise HTTPException(status_code=404, detail="Document not found")
    services.tutor.retriever.set_enabled(name, body.enabled)
    return next(d for d in _documents(services) if d.name == name)


@router.delete("/{name}", response_model=DocumentsChanged)
async def delete_document(name: str, services: ServicesDep) -> DocumentsChanged:
    try:
        deleted = services.library.delete(name)
    except DocumentError as e:
        raise HTTPException(status_code=409, detail=str(e)) from e
    if not deleted:
        raise HTTPException(status_code=404, detail="Document not found")
    return await _reindex(services)


@router.get("/{name}/file", response_class=FileResponse)
def open_document(name: str, services: ServicesDep) -> FileResponse:
    """The original file, for opening a cited page (append ``#page=N`` for PDFs)."""
    path = services.library.path_for(name)
    if path is None:
        raise HTTPException(status_code=404, detail="Document not found")
    kind = path.suffix.lower().lstrip(".")
    return FileResponse(
        path,
        media_type=_MEDIA_TYPES.get(kind),
        filename=path.name,
        content_disposition_type="inline",
    )
