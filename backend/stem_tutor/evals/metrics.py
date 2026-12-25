"""The numbers an evaluation reports. Pure functions, no models or files."""

from __future__ import annotations

import math
import re
from collections.abc import Sequence
from dataclasses import dataclass

from stem_tutor.core.citing import CITATION_RE
from stem_tutor.rag.chunking import tokenize

SUPPORT_THRESHOLD = 0.5

_SENTENCE_RE = re.compile(r"(?<=[.!?])\s+(?!\[Source)|\n+")
_NUMBER_RE = re.compile(r"[-+]?(?:\d[\d,]*\.?\d*|\.\d+)(?:e[-+]?\d+)?", re.IGNORECASE)


def mean(values: Sequence[float]) -> float | None:
    return sum(values) / len(values) if values else None


def percentile(values: Sequence[float], q: float) -> float:
    """The nearest-rank percentile: always a value that was measured."""
    if not values:
        raise ValueError("no values")
    ordered = sorted(values)
    return ordered[max(0, math.ceil(q / 100 * len(ordered)) - 1)]


def recall_at_k(ranked: Sequence[str], relevant: Sequence[str], k: int) -> float:
    """The share of the relevant documents that are among the first ``k``."""
    return len(set(ranked[:k]) & set(relevant)) / len(set(relevant))


def reciprocal_rank(ranked: Sequence[str], relevant: Sequence[str]) -> float:
    """1 for a relevant document in first place, 1/2 for second, … and 0 for none."""
    return next((1 / i for i, name in enumerate(ranked, 1) if name in relevant), 0.0)


def contains_number(text: str, expected: float, tolerance: float = 0.01) -> bool:
    """Whether any number in ``text`` is ``expected``, within a relative tolerance."""
    allowed = max(abs(expected) * tolerance, 1e-9)
    for match in _NUMBER_RE.findall(text.replace("−", "-")):
        try:
            if abs(float(match.replace(",", "")) - expected) <= allowed:
                return True
        except ValueError:
            continue
    return False


_RESULT_RE = re.compile(r"\d\s*[*×x/÷+\-]\s*\d[^=\n]*=")


def states_number(text: str, expected: float) -> bool:
    """Whether ``expected`` is the answer that ``text`` gives, at its start or its end.

    A number on the way there doesn't count: "60 passes, so 60 * 5 = 300" isn't 60.
    """
    text = CITATION_RE.sub("", text).strip()
    sentences = re.split(r"(?<=[.!?])\s+|\n+", text)
    with_number = [s for s in sentences if _NUMBER_RE.search(s)]
    for sentence in {sentences[0], *with_number[-1:]}:
        results = list(_RESULT_RE.finditer(sentence))
        if contains_number(sentence[results[-1].end() :] if results else sentence, expected):
            return True
    return False


@dataclass(frozen=True)
class CitationCheck:
    cited: int  # citations in the answer
    valid: int  # …that name a source the model was given
    supported: int  # …whose sentence shares enough words with that source


def check_citations(answer: str, sources: Sequence[str]) -> CitationCheck:
    """Whether citations point at real sources that could back the sentence they follow.

    Support is judged by shared words, which is cheap and repeatable but shallow: it
    catches a citation on an unrelated sentence, not a sentence that reuses the
    source's words to say something false.
    """
    cited = valid = supported = 0
    for sentence in _SENTENCE_RE.split(answer):
        groups = CITATION_RE.findall(sentence)
        if not groups:
            continue
        words = set(tokenize(CITATION_RE.sub(" ", sentence)))
        for number in (int(n) for group in groups for n in re.findall(r"\d+", group)):
            cited += 1
            if not 1 <= number <= len(sources):
                continue
            valid += 1
            shared = words & set(tokenize(sources[number - 1]))
            supported += bool(words) and len(shared) / len(words) >= SUPPORT_THRESHOLD
    return CitationCheck(cited, valid, supported)
