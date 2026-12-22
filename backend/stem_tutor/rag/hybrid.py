"""Hybrid retrieval: BM25 and vector search combined with Reciprocal Rank Fusion.

BM25 is good at exact terms ("phenol", "O(log n)"); embeddings are good at
paraphrase ("why is phenol acidic" vs "acidity of hydroxybenzene"). Their
scores live on different scales, so instead of adding scores we fuse *ranks*:

    rrf(d) = Σ_r 1 / (k + rank_r(d))

which is robust, parameter-light, and the standard way to combine retrievers.
"""

from __future__ import annotations

import json
import logging
import threading
from collections.abc import Iterable, Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Literal

from stem_tutor.core.types import Subject
from stem_tutor.rag.bm25 import BM25Index
from stem_tutor.rag.chunking import (
    Chunk,
    chunk_documents,
    document_paths,
    load_chunks,
    save_chunks,
)
from stem_tutor.rag.embeddings import Encoder, VectorIndex

log = logging.getLogger(__name__)

RRF_K = 60


def reciprocal_rank_fusion(
    rankings: Sequence[Sequence[int]], k: int = RRF_K
) -> list[tuple[int, float]]:
    """Fuse several ranked lists of ids into one ``(id, score)`` list, best first.

    Ties keep the order in which ids were first seen, so the result is deterministic.
    """
    scores: dict[int, float] = {}
    for ranking in rankings:
        for rank, doc in enumerate(ranking, start=1):
            scores[doc] = scores.get(doc, 0.0) + 1.0 / (k + rank)
    return sorted(scores.items(), key=lambda item: item[1], reverse=True)


@dataclass(frozen=True)
class RetrievedChunk:
    chunk: Chunk
    score: float  # fused RRF score
    retrievers: tuple[str, ...]  # which retrievers found it: "bm25", "vector"


@dataclass(frozen=True)
class IndexProgress:
    """How far a running re-index has got."""

    stage: Literal["reading", "embedding"]
    done: int
    total: int  # files while reading, passages while embedding
    current: str | None = None  # the file being read


@dataclass(frozen=True)
class _Snapshot:
    chunks: list[Chunk]
    bm25: BM25Index
    vectors: VectorIndex | None


class HybridRetriever:
    """Owns the chunk store and both indexes. Safe to query while re-indexing."""

    def __init__(self, index_dir: Path, encoder: Encoder | None = None) -> None:
        self.index_dir = index_dir
        self.encoder = encoder
        self._snap = _Snapshot([], BM25Index([]), None)
        self._rebuild_lock = threading.Lock()
        self.progress: IndexProgress | None = None  # None when nothing is being indexed
        self._disabled = self._load_disabled()
        # Documents that belong to certain subjects (notes from curriculum packs). The
        # student's own files aren't listed and are searched for every subject.
        self.subjects: dict[str, frozenset[Subject]] = {}

    # -- state ---------------------------------------------------------------
    @property
    def chunks(self) -> list[Chunk]:
        return self._snap.chunks

    @property
    def has_vectors(self) -> bool:
        return self._snap.vectors is not None and self.encoder is not None

    @property
    def chunks_path(self) -> Path:
        return self.index_dir / "chunks.jsonl"

    # -- documents switched off by the student ---------------------------------
    @property
    def disabled(self) -> frozenset[str]:
        """Names of documents that are indexed but must not be searched."""
        return self._disabled

    @property
    def _disabled_path(self) -> Path:
        return self.index_dir / "disabled.json"

    def _load_disabled(self) -> frozenset[str]:
        try:
            return frozenset(map(str, json.loads(self._disabled_path.read_text(encoding="utf-8"))))
        except FileNotFoundError:
            return frozenset()
        except (OSError, ValueError, TypeError) as e:
            log.warning("Ignoring unreadable %s: %s", self._disabled_path, e)
            return frozenset()

    def set_enabled(self, source: str, enabled: bool) -> None:
        """Switch a document on or off for search. Takes effect at once, no re-index."""
        self._store_disabled(self._disabled - {source} if enabled else self._disabled | {source})

    def _store_disabled(self, names: Iterable[str]) -> None:
        self._disabled = frozenset(names)
        self.index_dir.mkdir(parents=True, exist_ok=True)
        self._disabled_path.write_text(json.dumps(sorted(self._disabled)), encoding="utf-8")

    # -- building --------------------------------------------------------------
    def load(self) -> None:
        """Load a previously built index from ``index_dir``."""
        chunks = load_chunks(self.chunks_path)
        vectors = VectorIndex.load(self.index_dir) if self.encoder else None
        if vectors is not None:
            if vectors.size != len(chunks):
                log.warning(
                    "Ignoring vector index: %d embeddings for %d chunks. Re-run ingest.",
                    vectors.size,
                    len(chunks),
                )
                vectors = None
            elif self.encoder is not None and vectors.model_name != self.encoder.model_name:
                log.warning(
                    "Ignoring vector index built with %s (configured: %s). Re-run ingest.",
                    vectors.model_name,
                    self.encoder.model_name,
                )
                vectors = None
        self._snap = _Snapshot(chunks, BM25Index(chunks), vectors)
        log.info("Loaded %d chunks (vectors: %s)", len(chunks), vectors is not None)

    def rebuild(
        self, docs_dirs: Path | Sequence[Path], chunk_size: int = 900, overlap: int = 150
    ) -> int:
        """Re-chunk the documents and rebuild every index. Returns the chunk count.

        ``progress`` says how far it has got, and is ``None`` again at the end.
        """
        dirs = [docs_dirs] if isinstance(docs_dirs, Path) else list(docs_dirs)
        with self._rebuild_lock:
            try:
                return self._rebuild(dirs, chunk_size, overlap)
            finally:
                self.progress = None

    def _rebuild(self, dirs: list[Path], chunk_size: int, overlap: int) -> int:
        dirs[0].mkdir(parents=True, exist_ok=True)

        def on_file(name: str, index: int, total: int) -> None:
            self.progress = IndexProgress("reading", index, total, name)

        chunks = chunk_documents(dirs, chunk_size, overlap, on_file=on_file)
        save_chunks(chunks, self.chunks_path)
        vectors = None
        if self.encoder is not None:
            total = len(chunks)

            def on_batch(done: int) -> None:
                self.progress = IndexProgress("embedding", done, total)

            on_batch(0)
            try:
                vectors = VectorIndex.build([c.text for c in chunks], self.encoder, on_batch)
                vectors.save(self.index_dir)
            except Exception:  # e.g. the embedding model isn't on this computer yet
                log.exception("Embedding failed; keyword search still works")
                vectors = None
                VectorIndex.discard(self.index_dir)
        # Swap in one assignment so concurrent readers see old or new, never a mix.
        self._snap = _Snapshot(chunks, BM25Index(chunks), vectors)
        # Forget the off switch of documents that are gone, so a new file that happens
        # to reuse the name isn't silently ignored.
        if stale := self._disabled - {p.name for p in document_paths(dirs)}:
            self._store_disabled(self._disabled - stale)
        log.info("Indexed %d chunks from %s", len(chunks), ", ".join(map(str, dirs)))
        return len(chunks)

    # -- query ---------------------------------------------------------------
    def retrieve(
        self, query: str, top_k: int = 3, candidates: int = 8, subject: Subject | None = None
    ) -> list[RetrievedChunk]:
        """The best chunks for ``query``, leaving out documents that are switched off or,
        when ``subject`` is given, that belong to other subjects."""
        snap = self._snap
        excluded = self._disabled | {
            name for name, subjects in self.subjects.items() if subject and subject not in subjects
        }
        if not snap.chunks:
            return []

        # Rank everything when some documents are left out, so they can't use up the
        # candidate slots, then drop them.
        pool = len(snap.chunks) if excluded else candidates

        def allowed(ranked: list[tuple[int, float]]) -> list[int]:
            return [i for i, _ in ranked if snap.chunks[i].source not in excluded][:candidates]

        rankings = {"bm25": allowed(snap.bm25.search(query, pool))}
        if snap.vectors is not None and self.encoder is not None:
            try:
                rankings["vector"] = allowed(snap.vectors.search(query, self.encoder, pool))
            except Exception:
                log.exception("Vector search failed; continuing with BM25 only")

        fused = reciprocal_rank_fusion(list(rankings.values()))[:top_k]
        return [
            RetrievedChunk(
                chunk=snap.chunks[i],
                score=score,
                retrievers=tuple(name for name, ranked in rankings.items() if i in ranked),
            )
            for i, score in fused
        ]
