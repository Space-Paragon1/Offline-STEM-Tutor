"""Keyword retrieval with BM25.

The index is rebuilt from the chunks at startup instead of being unpickled from
disk: it takes milliseconds for a textbook-sized corpus, and loading pickles
would run arbitrary code if the index file were ever replaced.
"""

from __future__ import annotations

from collections.abc import Sequence

from rank_bm25 import BM25Okapi

from stem_tutor.rag.chunking import Chunk, tokenize

# Ignored in queries: otherwise "what does the ..." matches every document a little.
STOPWORDS = frozenset(
    [
        "a",
        "an",
        "and",
        "are",
        "as",
        "at",
        "be",
        "by",
        "can",
        "could",
        "do",
        "does",
        "for",
        "from",
        "how",
        "i",
        "in",
        "is",
        "it",
        "its",
        "me",
        "of",
        "on",
        "or",
        "please",
        "show",
        "so",
        "tell",
        "that",
        "the",
        "their",
        "there",
        "these",
        "this",
        "to",
        "was",
        "we",
        "what",
        "when",
        "where",
        "which",
        "who",
        "why",
        "will",
        "with",
        "would",
        "you",
        "your",
    ]
)


class BM25Index:
    def __init__(self, chunks: Sequence[Chunk]) -> None:
        self.size = len(chunks)
        self._bm25 = BM25Okapi([tokenize(c.text) for c in chunks]) if chunks else None

    def search(self, query: str, k: int) -> list[tuple[int, float]]:
        """Return ``(chunk_index, score)`` for the top ``k`` chunks with a positive score."""
        if self._bm25 is None:
            return []
        words = tokenize(query)
        tokens = [w for w in words if w not in STOPWORDS] or words
        if not tokens:
            return []
        scores = self._bm25.get_scores(tokens)
        ranked = sorted(range(len(scores)), key=lambda i: scores[i], reverse=True)[:k]
        return [(i, float(scores[i])) for i in ranked if scores[i] > 0]
