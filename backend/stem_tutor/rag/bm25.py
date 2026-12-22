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


_ENDINGS = ("ings", "ing", "edly", "ed", "es", "s", "e")


def stem(word: str) -> str:
    """Cut common English endings, so "nested functions" finds "a nested function".

    Deliberately light: only endings that change a word's form and not its meaning, so
    "ionic" and "ionise" stay apart. The result needn't be a word, because documents and
    questions are cut the same way. Short words and anything with a digit, such as
    formulas, are left alone.
    """
    if len(word) < 4 or not word.isalpha() or word.endswith(("ss", "us", "is")):
        return word
    if word.endswith("ies") and len(word) > 4:
        return word[:-3] + "y"
    for ending in _ENDINGS:
        base = word.removesuffix(ending)
        if base != word and len(base) >= 3 and any(c in "aeiouy" for c in base):
            if (
                ending not in ("es", "s", "e")
                and base[-1] == base[-2]
                and base[-1] not in "lsz"
                and len(base) > 3
            ):
                base = base[:-1]  # stopped -> stop
            return base
    return word


class BM25Index:
    def __init__(self, chunks: Sequence[Chunk]) -> None:
        self.size = len(chunks)
        self._bm25 = (
            BM25Okapi([[stem(w) for w in tokenize(c.text)] for c in chunks]) if chunks else None
        )

    def search(self, query: str, k: int) -> list[tuple[int, float]]:
        """Return ``(chunk_index, score)`` for the top ``k`` chunks with a positive score."""
        if self._bm25 is None:
            return []
        words = tokenize(query)
        tokens = [w for w in words if w not in STOPWORDS] or words
        if not tokens:
            return []
        scores = self._bm25.get_scores([stem(t) for t in tokens])
        ranked = sorted(range(len(scores)), key=lambda i: scores[i], reverse=True)[:k]
        return [(i, float(scores[i])) for i in ranked if scores[i] > 0]
