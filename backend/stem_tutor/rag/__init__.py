"""Retrieval-augmented generation: chunking, BM25, embeddings and hybrid fusion."""

from stem_tutor.rag.chunking import Chunk
from stem_tutor.rag.hybrid import HybridRetriever, RetrievedChunk, reciprocal_rank_fusion

__all__ = ["Chunk", "HybridRetriever", "RetrievedChunk", "reciprocal_rank_fusion"]
