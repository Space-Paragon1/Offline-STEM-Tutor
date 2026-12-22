"""Writing the notes bundled in curriculum packs to disk, so retrieval can index them."""

from __future__ import annotations

from collections.abc import Iterable
from pathlib import Path

from stem_tutor.core.types import Subject
from stem_tutor.learning.models import Pack
from stem_tutor.storage.documents import safe_filename


def pack_document_name(pack_id: str, name: str) -> str:
    """``intro-math`` + ``quadratics.md`` → ``intro-math - quadratics.md``.

    The prefix shows where a cited note comes from and keeps two packs apart.
    """
    return safe_filename(f"{pack_id} - {name}")


def pack_document_subjects(packs: Iterable[Pack]) -> dict[str, frozenset[Subject]]:
    """Which subjects each note belongs to: those of its pack's skills."""
    return {
        pack_document_name(pack.id, doc.name): frozenset(s.subject for s in pack.skills)
        for pack in packs
        for doc in pack.documents
    }


def sync_pack_documents(packs: Iterable[Pack], target: Path) -> bool:
    """Make ``target`` hold exactly the packs' notes. Returns whether anything changed.

    ``target`` belongs to this function: files that no longer come from a pack are
    removed. The student's own files live in a different folder.
    """
    wanted = {
        pack_document_name(pack.id, doc.name): doc.text for pack in packs for doc in pack.documents
    }
    changed = False
    if target.is_dir():
        for path in target.iterdir():
            if path.is_file() and path.name not in wanted:
                path.unlink()
                changed = True
    for name, text in wanted.items():
        path = target / name
        if path.is_file() and path.read_text(encoding="utf-8") == text:
            continue
        target.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding="utf-8")
        changed = True
    return changed
