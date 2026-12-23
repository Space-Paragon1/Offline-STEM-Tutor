"""Says which source each sentence of an answer comes from.

Small models rarely write ``[Source N]``, whatever the prompt says, so the app works it
out: each sentence is compared with the passages the model was given and gets a citation
if one of them clearly says the same thing. Words decide, not meaning, so a missed
citation is normal and a wrong one should be rare: when in doubt, there is none.
"""

from __future__ import annotations

import re
from collections.abc import Iterable, Iterator, Sequence
from dataclasses import dataclass
from itertools import pairwise

from stem_tutor.rag.chunking import tokenize

MIN_COVERAGE = 0.6  # share of a sentence's words that the passage must contain
MIN_SHARED = 3  # …and how many, at least
MIN_NEW = 2  # …of which this many aren't just the question repeated

CITATION_RE = re.compile(r"\[Sources?\s+(\d+(?:\s*(?:,|and|&)\s*(?:Source\s+)?\d+)*)\]", re.I)

_BREAK_RE = re.compile(r"(?<=[.!?:])[\"')*_]*\s+(?=\S)")
_ABBREVIATION_RE = re.compile(
    r"(?:\b(?:e\.g|i\.e|etc|vs|cf|fig|eq|approx|dr|mr|ms)|^\W*\d+)\.$", re.I
)
_FENCE_RE = re.compile(r"^\s*(```|~~~)")
_NOT_PROSE_RE = re.compile(r"^\s*(#|\||\$\$|\\\[|>|(?:-{3,}|\*{3,}|_{3,})\s*$)")
_LIST_RE = re.compile(r"\s*(?:[-*+]|\d+[.)])\s+")
_NUMBER_RE = re.compile(r"\d+(?:\.\d+)?")
_LATEX_RE = re.compile(r"\\[a-zA-Z]+")
_NEGATION_RE = re.compile(r"\b(?:not|no|never|none|cannot|neither|nor|without)\b|n['’]t\b", re.I)
_SUFFIXES = ("ations", "ation", "ingly", "ings", "ing", "edly", "ies", "ed", "es", "ly", "s", "e")

_STOPWORDS = frozenset(
    """a about after all also an and any are as at be because been before being both but by can
    could did do does each for from get gets had has have how if in into is it its itself just
    let like may means might more most much must no not of on one only or other our out over same
    should so some such than that the their them then there these they this those through thus
    to too until up us use used uses using very was way we were what when where which while who
    why will with would you your example called""".split()  # noqa: SIM905 - easier to read than a list
)

_OPPOSITES: dict[str, set[str]] = {}
for _one, _other in (
    ("more", "fewer"),
    ("more", "less"),
    ("higher", "lower"),
    ("high", "low"),
    ("larger", "smaller"),
    ("greater", "smaller"),
    ("faster", "slower"),
    ("increases", "decreases"),
    ("increase", "decrease"),
    ("raises", "lowers"),
    ("positive", "negative"),
    ("gains", "loses"),
    ("gain", "loss"),
    ("strong", "weak"),
    ("stronger", "weaker"),
    ("before", "after"),
    ("first", "last"),
    ("maximum", "minimum"),
    ("always", "never"),
    ("odd", "even"),
    ("above", "below"),
    ("left", "right"),
):
    _OPPOSITES.setdefault(_one, set()).add(_other)
    _OPPOSITES.setdefault(_other, set()).add(_one)


def add_citations(answer: str, passages: Sequence[str], question: str = "") -> str:
    """``answer`` with ``[Source N]`` after the sentences that ``passages[N - 1]`` backs.

    If the model cited sources itself, its citations stay as they are, except those of
    sources that don't exist. Code, headings, tables and questions are left alone.
    """
    if CITATION_RE.search(answer):
        return _drop_invalid(answer, len(passages))
    sources = [_statements(p) for p in passages]
    asked = _words(question)
    lines = answer.split("\n")
    fenced = displayed = False
    for i, line in enumerate(lines):
        if _FENCE_RE.match(line):
            fenced = not fenced
            continue
        if line.count("$$") % 2:
            displayed = not displayed
            continue
        if not fenced and not displayed and not _NOT_PROSE_RE.match(line):
            lines[i] = _cite_line(line, sources, asked)
    return "\n".join(lines)


def strip_citations(text: str) -> str:
    """Without citations: the numbers mean nothing next to another answer's sources."""
    return re.sub(rf"[ \t]*{CITATION_RE.pattern}", "", text, flags=re.I)


def best_source(sentence: str, passages: Sequence[str], question: str = "") -> int | None:
    """The number (from 1) of the passage that backs ``sentence``, if one clearly does."""
    return _best(sentence, [_statements(p) for p in passages], _words(question))


# -- internals -------------------------------------------------------------------------


@dataclass(frozen=True)
class _Statement:
    words: frozenset[str]  # that carry meaning, without their endings
    numbers: frozenset[str]
    negated: bool
    all_words: frozenset[str]

    def contradicts(self, other: _Statement) -> bool:
        """Whether one says "more" where the other only says "fewer"."""
        return self.negated != other.negated or any(
            opposite in other.all_words and word not in other.all_words
            for word in self.all_words
            for opposite in _OPPOSITES.get(word, ())
        )


def _drop_invalid(answer: str, count: int) -> str:
    def keep(match: re.Match[str]) -> str:
        numbers = [n for n in re.findall(r"\d+", match[1]) if 1 <= int(n) <= count]
        return f"[Source {', '.join(numbers)}]" if numbers else ""

    return CITATION_RE.sub(keep, answer).rstrip()


def _cite_line(line: str, sources: Sequence[Sequence[_Statement]], asked: frozenset[str]) -> str:
    marker = _LIST_RE.match(line)  # its number says nothing about the source
    start = marker.end() if marker else 0
    pieces = list(_split(line[start:]))
    found = [_best(sentence, sources, asked) for sentence, _ in pieces]
    found.append(None)
    out = [line[:start]]
    # A run of sentences from one source gets one citation, after the last of them.
    for (sentence, space), (source, following) in zip(pieces, pairwise(found), strict=True):
        out.append(sentence)
        if source is not None and source != following:
            out.append(f" [Source {source}]")
        out.append(space)
    return "".join(out)


def _split(line: str) -> Iterator[tuple[str, str]]:
    """The sentences of a line, each with the space that follows it."""
    start = 0
    for match in _BREAK_RE.finditer(line):
        end = match.start() + len(match[0].rstrip())
        before = line[start:end]
        inside = before.count("`") % 2 or before.count("$") % 2  # code or math
        if inside or _ABBREVIATION_RE.search(before):
            continue
        yield before, line[end : match.end()]
        start = match.end()
    rest = line[start:]
    yield rest.rstrip(), rest[len(rest.rstrip()) :]


def _best(
    sentence: str, sources: Iterable[Sequence[_Statement]], asked: frozenset[str]
) -> int | None:
    if sentence.rstrip("*_\"') ").endswith(("?", ":")):
        return None
    said = _statement(sentence)
    if len(said.words) < MIN_SHARED:
        return None
    best: tuple[float, int] | None = None
    for number, statements in enumerate(sources, 1):
        for statement in statements:
            shared = said.words & statement.words
            coverage = len(shared) / len(said.words)
            if (
                coverage >= MIN_COVERAGE
                and len(shared) >= MIN_SHARED
                and len(shared - asked) >= MIN_NEW
                and said.numbers <= statement.numbers
                and not said.contradicts(statement)
                and (best is None or coverage > best[0])
            ):
                best = coverage, number
    return best[1] if best else None


def _statements(passage: str) -> list[_Statement]:
    """Each sentence of a passage, and each pair of neighbours: answers often join two."""
    sentences = [s for line in passage.splitlines() for s, _ in _split(line) if s]
    pairs = [f"{a} {b}" for a, b in pairwise(sentences)]
    return [_statement(s) for s in (*sentences, *pairs)]


def _statement(text: str) -> _Statement:
    return _Statement(
        words=_words(text),
        numbers=frozenset(_NUMBER_RE.findall(text)),
        negated=bool(_NEGATION_RE.search(text)),
        all_words=frozenset(tokenize(text)),
    )


def _words(text: str) -> frozenset[str]:
    text = _LATEX_RE.sub(" ", text)
    return frozenset(
        _stem(w) for w in tokenize(text) if len(w) > 1 and w not in _STOPWORDS and not w.isdigit()
    )


def _stem(word: str) -> str:
    """Crude, but it only has to make "stores", "stored" and "storing" the same."""
    word = word.replace("isation", "ization").replace("ise", "ize")
    for suffix in _SUFFIXES:
        if word.endswith(suffix) and len(word) - len(suffix) >= 3:
            word = word[: -len(suffix)]
            break
    return word[:-1] if len(word) > 3 and word[-1] == word[-2] else word
