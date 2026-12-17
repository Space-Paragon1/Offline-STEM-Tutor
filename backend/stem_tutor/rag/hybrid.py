"""Hybrid retrieval: BM25 and vector search combined with Reciprocal Rank Fusion.

BM25 is good at exact terms ("phenol", "O(log n)"); embeddings are good at
paraphrase ("why is phenol acidic" vs "acidity of hydroxybenzene"). Their
scores live on different scales, so instead of adding scores we fuse *ranks*:

    rrf(d) = Σ_r 1 / (k + rank_r(d))

which is robust, parameter-light, and the standard way to combine retrievers.
"""

from __future__ import annotations

import logging
import threading
from collections.abc import Sequence
from dataclasses import dataclass
from pathlib import Path

from stem_tutor.rag.bm25 import BM25Index
from stem_tutor.rag.chunking import Chunk, chunk_documents, load_chunks, save_chunks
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

    def rebuild(self, docs_dir: Path, chunk_size: int = 900, overlap: int = 150) -> int:
        """Re-chunk ``docs_dir`` and rebuild every index. Returns the chunk count."""
        with self._rebuild_lock:
            docs_dir.mkdir(parents=True, exist_ok=True)
            chunks = chunk_documents(docs_dir, chunk_size, overlap)
            save_chunks(chunks, self.chunks_path)
            vectors = None
            if self.encoder is not None:
                vectors = VectorIndex.build([c.text for c in chunks], self.encoder)
                vectors.save(self.index_dir)
            # Swap in one assignment so concurrent readers see old or new, never a mix.
            self._snap = _Snapshot(chunks, BM25Index(chunks), vectors)
            log.info("Indexed %d chunks from %s", len(chunks), docs_dir)
            return len(chunks)

    # -- query ---------------------------------------------------------------
    def retrieve(self, query: str, top_k: int = 3, candidates: int = 8) -> list[RetrievedChunk]:
        snap = self._snap
        if not snap.chunks:
            return []

        rankings: dict[str, list[int]] = {
            "bm25": [i for i, _ in snap.bm25.search(query, candidates)],
        }
        if snap.vectors is not None and self.encoder is not None:
            try:
                rankings["vector"] = [
                    i for i, _ in snap.vectors.search(query, self.encoder, candidates)
                ]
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
