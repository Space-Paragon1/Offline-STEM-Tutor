"""The student's document library: the files in ``data/docs`` that retrieval searches."""

from __future__ import annotations

import os
import re
import tempfile
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import BinaryIO, Literal

from stem_tutor.rag.chunking import SUPPORTED_SUFFIXES, document_paths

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
    origin: Literal["upload", "pack"] = "upload"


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
    """The student's files in ``docs_dir``, plus read-only notes from curriculum packs."""

    def __init__(
        self,
        docs_dir: Path,
        max_bytes: int = 50 * 1024 * 1024,
        pack_docs_dir: Path | None = None,
    ) -> None:
        self.docs_dir = docs_dir
        self.max_bytes = max_bytes
        self.pack_docs_dir = pack_docs_dir

    @property
    def folders(self) -> list[Path]:
        """What retrieval indexes. The student's own files come first."""
        return [self.docs_dir, *([self.pack_docs_dir] if self.pack_docs_dir else [])]

    def documents(self) -> list[DocumentInfo]:
        docs = []
        for path in document_paths(self.folders):
            st = path.stat()
            docs.append(
                DocumentInfo(
                    name=path.name,
                    size_bytes=st.st_size,
                    modified_at=datetime.fromtimestamp(st.st_mtime, timezone.utc).isoformat(
                        timespec="seconds"
                    ),
                    kind=path.suffix.lower().lstrip("."),
                    origin="upload" if path.parent == self.docs_dir else "pack",
                )
            )
        return sorted(docs, key=lambda d: (d.origin == "pack", d.name.lower()))

    def path_for(self, name: str) -> Path | None:
        """The path of an existing document, or ``None``. Never escapes the library."""
        for folder in self.folders:
            candidate = (folder / name).resolve()
            if (
                candidate.parent == folder.resolve()
                and candidate.is_file()
                and candidate.suffix.lower() in SUPPORTED_SUFFIXES
            ):
                return candidate
        return None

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
        if path.parent != self.docs_dir.resolve():
            raise DocumentError(f"{name} comes with a curriculum pack. Switch it off instead.")
        path.unlink()
        return True
