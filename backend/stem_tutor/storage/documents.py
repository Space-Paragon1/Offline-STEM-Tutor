"""The student's document library: the files in ``data/docs`` that retrieval searches."""

from __future__ import annotations

import os
import re
import tempfile
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import BinaryIO

from stem_tutor.rag.chunking import SUPPORTED_SUFFIXES

_UNSAFE_CHARS_RE = re.compile(r"[^\w\-. ()]+")
_COPY_BUFFER = 1024 * 1024


class DocumentError(ValueError):
    """A user-facing problem with an upload (bad name, wrong type, too large)."""


@dataclass(frozen=True)
class DocumentInfo:
    name: str
    size_bytes: int
    modified_at: str
    kind: str  # "pdf", "md" or "txt"


def safe_filename(name: str) -> str:
    """Reduce an uploaded file name to a safe, flat name inside the library.

    Drops any directory part (so ``../../etc/passwd`` becomes ``passwd``),
    replaces unusual characters, and refuses hidden or extension-less names.
    """
    base = re.split(r"[\\/]", name.strip())[-1]
    base = _UNSAFE_CHARS_RE.sub("_", base).strip(" .")
    if not base or base.startswith("."):
        raise DocumentError("Invalid file name.")
    suffix = Path(base).suffix.lower()
    if suffix not in SUPPORTED_SUFFIXES:
        allowed = ", ".join(SUPPORTED_SUFFIXES)
        raise DocumentError(f"Unsupported file type {suffix or '(none)'!r}. Allowed: {allowed}.")
    return base


class DocumentLibrary:
    def __init__(self, docs_dir: Path, max_bytes: int = 50 * 1024 * 1024) -> None:
        self.docs_dir = docs_dir
        self.max_bytes = max_bytes

    def documents(self) -> list[DocumentInfo]:
        if not self.docs_dir.exists():
            return []
        docs = []
        for path in sorted(self.docs_dir.iterdir(), key=lambda p: p.name.lower()):
            if path.is_file() and path.suffix.lower() in SUPPORTED_SUFFIXES:
                st = path.stat()
                docs.append(
                    DocumentInfo(
                        name=path.name,
                        size_bytes=st.st_size,
                        modified_at=datetime.fromtimestamp(st.st_mtime, timezone.utc).isoformat(
                            timespec="seconds"
                        ),
                        kind=path.suffix.lower().lstrip("."),
                    )
                )
        return docs

    def path_for(self, name: str) -> Path | None:
        """The path of an existing document, or ``None``. Never escapes the library."""
        candidate = (self.docs_dir / name).resolve()
        root = self.docs_dir.resolve()
        if candidate.parent != root or not candidate.is_file():
            return None
        if candidate.suffix.lower() not in SUPPORTED_SUFFIXES:
            return None
        return candidate

    def save(self, filename: str, data: BinaryIO, overwrite: bool = True) -> DocumentInfo:
        """Copy ``data`` into the library atomically, enforcing the size limit."""
        name = safe_filename(filename)
        self.docs_dir.mkdir(parents=True, exist_ok=True)
        target = self.docs_dir / name
        if target.exists() and not overwrite:
            raise DocumentError(f"{name} already exists.")

        fd, tmp_name = tempfile.mkstemp(dir=self.docs_dir, prefix=".upload-")
        tmp = Path(tmp_name)
        try:
            written = 0
            with os.fdopen(fd, "wb") as out:
                while chunk := data.read(_COPY_BUFFER):
                    written += len(chunk)
                    if written > self.max_bytes:
                        limit_mb = self.max_bytes // (1024 * 1024)
                        raise DocumentError(f"{name} is larger than the {limit_mb} MB limit.")
                    out.write(chunk)
            if written == 0:
                raise DocumentError(f"{name} is empty.")
            tmp.replace(target)
        finally:
            tmp.unlink(missing_ok=True)

        return next(d for d in self.documents() if d.name == name)

    def delete(self, name: str) -> bool:
        path = self.path_for(name)
        if path is None:
            return False
        path.unlink()
        return True
