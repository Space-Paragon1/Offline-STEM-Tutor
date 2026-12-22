"""Reading documents and splitting them into overlapping chunks."""

from __future__ import annotations

import json
import logging
import re
from collections.abc import Callable, Iterable, Sequence
from dataclasses import asdict, dataclass
from pathlib import Path

log = logging.getLogger(__name__)

SUPPORTED_SUFFIXES = (".pdf", ".txt", ".md")
_WORD_RE = re.compile(r"\w+")


@dataclass(frozen=True)
class Chunk:
    id: str
    source: str  # file name
    page: int  # 1-based page number; 0 when the format has no pages
    text: str


def normalize(text: str) -> str:
    return " ".join(text.replace("\u00a0", " ").split())


def tokenize(text: str) -> list[str]:
    return [t.lower() for t in _WORD_RE.findall(text)]


def chunk_text(text: str, chunk_size: int = 900, overlap: int = 150) -> list[str]:
    """Split ``text`` into chunks of about ``chunk_size`` characters.

    Chunks end at a word boundary where possible, and consecutive chunks share
    roughly ``overlap`` characters so a sentence cut at the edge still appears
    whole in one of them.
    """
    if overlap >= chunk_size:
        raise ValueError("overlap must be smaller than chunk_size")
    text = text.strip()
    if not text:
        return []

    chunks: list[str] = []
    start = 0
    n = len(text)
    while start < n:
        end = min(n, start + chunk_size)
        if end < n:
            space = text.rfind(" ", start + chunk_size // 2, end)
            if space != -1:
                end = space
        piece = text[start:end].strip()
        if piece:
            chunks.append(piece)
        if end >= n:
            break
        next_start = max(end - overlap, start + 1)
        space = text.find(" ", next_start, end)
        start = space + 1 if space != -1 else next_start
    return chunks


def read_document(path: Path) -> list[tuple[int, str]]:
    """Return ``(page, text)`` pairs for a supported file."""
    suffix = path.suffix.lower()
    if suffix == ".pdf":
        from pypdf import PdfReader

        reader = PdfReader(str(path))
        return [(i, normalize(p.extract_text() or "")) for i, p in enumerate(reader.pages, 1)]
    if suffix in (".txt", ".md"):
        return [(0, normalize(path.read_text(encoding="utf-8", errors="ignore")))]
    raise ValueError(f"Unsupported file type: {path.name}")


def document_paths(docs_dirs: Sequence[Path]) -> list[Path]:
    """Supported files in ``docs_dirs``, sorted. The first folder wins a name clash."""
    found: dict[str, Path] = {}
    for d in docs_dirs:
        if d.is_dir():
            for path in sorted(d.iterdir()):
                if path.is_file() and path.suffix.lower() in SUPPORTED_SUFFIXES:
                    found.setdefault(path.name, path)
    return [found[name] for name in sorted(found)]


def chunk_documents(
    docs_dirs: Path | Sequence[Path],
    chunk_size: int = 900,
    overlap: int = 150,
    min_chars: int = 30,
    on_file: Callable[[str, int, int], None] | None = None,
) -> list[Chunk]:
    """Chunk every supported file (sorted, so ids are stable).

    ``on_file(name, index, total)`` is called before each file is read.
    """
    paths = document_paths([docs_dirs] if isinstance(docs_dirs, Path) else docs_dirs)
    chunks: list[Chunk] = []
    for index, path in enumerate(paths):
        if on_file is not None:
            on_file(path.name, index, len(paths))
        try:
            pages = read_document(path)
        except Exception:
            log.exception("Skipping unreadable document %s", path.name)
            continue
        for page, text in pages:
            for j, piece in enumerate(chunk_text(text, chunk_size, overlap)):
                if len(piece) < min_chars:
                    continue
                chunks.append(Chunk(f"{path.name}::p{page}::c{j}", path.name, page, piece))
        log.info("Chunked %s", path.name)
    return chunks


def save_chunks(chunks: Iterable[Chunk], path: Path) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8") as f:
        for c in chunks:
            f.write(json.dumps(asdict(c), ensure_ascii=False) + "\n")


def load_chunks(path: Path) -> list[Chunk]:
    if not path.exists():
        return []
    chunks = []
    with path.open(encoding="utf-8") as f:
        for line in f:
            if line.strip():
                d = json.loads(line)
                chunks.append(Chunk(d["id"], d["source"], int(d["page"]), d["text"]))
    return chunks
