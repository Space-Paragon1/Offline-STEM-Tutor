"""The document library: upload, list, delete and open the files retrieval searches."""

from __future__ import annotations

from collections import Counter
from dataclasses import asdict

from fastapi import APIRouter, HTTPException, UploadFile
from fastapi.responses import FileResponse
from starlette.concurrency import run_in_threadpool

from stem_tutor.api.deps import Services, ServicesDep
from stem_tutor.api.schemas import DocumentOut, DocumentsChanged
from stem_tutor.storage.documents import DocumentError

router = APIRouter(prefix="/documents", tags=["documents"])

_MEDIA_TYPES = {"pdf": "application/pdf", "md": "text/markdown", "txt": "text/plain"}


def _documents(services: Services) -> list[DocumentOut]:
    chunks = Counter(c.source for c in services.tutor.retriever.chunks)
    return [
        DocumentOut(**asdict(d), chunks=chunks.get(d.name, 0)) for d in services.library.documents()
    ]


async def _reindex(services: Services) -> DocumentsChanged:
    s = services.tutor.settings
    count = await run_in_threadpool(
        services.tutor.retriever.rebuild, s.docs_dir, s.chunk_size, s.chunk_overlap
    )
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


@router.delete("/{name}", response_model=DocumentsChanged)
async def delete_document(name: str, services: ServicesDep) -> DocumentsChanged:
    if not services.library.delete(name):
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
