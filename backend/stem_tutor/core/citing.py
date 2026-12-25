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
FEW_NEW = 3  # with no more than this, the match must be complete: see _coverage
MIN_AGAINST = 0.5  # share at which a sentence that says the opposite counts against a passage

CITATION_RE = re.compile(r"\[Sources?\s+(\d+(?:\s*(?:,|and|&)\s*(?:Source\s+)?\d+)*)\]", re.I)

# Small models copy the prompt's "[Source N]" as it is, and its label for a passage:
# "[Source 1] (stacks.md p0)", or with no space, which would show as a broken link.
_PLACEHOLDER_RE = re.compile(r"[ \t]*\[Source N\](?:[ \t]*\([^()\n]*\))?")
_LABEL_RE = re.compile(
    r"(\[Sources?\s+[\d, and&]+\])[ \t]*\([^()\n]*\.(?:md|txt|pdf)\b[^()\n]*\)", re.IGNORECASE
)
_BREAK_RE = re.compile(r"(?<=[.!?:])[\"')*_]*\s+(?=\S)")
_ABBREVIATION_RE = re.compile(
    r"(?:\b(?:e\.g|i\.e|etc|vs|cf|fig|eq|approx|dr|mr|ms)|^\W*\d+)\.$", re.I
)
_FENCE_RE = re.compile(r"^\s*(```|~~~)")
_NOT_PROSE_RE = re.compile(r"^\s*(#|\||\$\$|\\\[|>|(?:-{3,}|\*{3,}|_{3,})\s*$)")
_LIST_RE = re.compile(r"\s*(?:[-*+]|\d+[.)])\s+")
_NUMBER_RE = re.compile(r"\d+(?:\.\d+)?")
_LATEX_RE = re.compile(r"\\[a-zA-Z]+")
_NEGATION_RE = re.compile(r"\b(?:not|no|never|none|cannot|neither|nor)\b|n['’]t\b", re.I)
_SUFFIXES = ("ations", "ation", "ingly", "ings", "ing", "edly", "ies", "ed", "es", "ly", "s", "e")

# "A strong acid ionises completely, while a weak one …" says two things.
_CLAUSE_RE = re.compile(
    r"[,;:()]|\b(?:and|but|while|whereas|because|so|although|which)\b", re.IGNORECASE
)

_STOPWORDS = frozenset(
    """a about after all also an and any are as at be because been before being both but by can
    could did do does each for from get gets had has have how if in into is it its itself just
    let like may means might more most much must no not of on one only or other our out over same
    should so some such than that the their them then there these they this those through thus
    to too until up us use used uses using very was way we were what when where which while who
    why will with would you your example called""".split()  # noqa: SIM905 - easier to read than a list
)


def _stem(word: str) -> str:
    """Crude, but it only has to make "stores", "stored" and "storing" the same."""
    word = word.replace("isation", "ization").replace("ise", "ize")
    for suffix in _SUFFIXES:
        if word.endswith(suffix) and len(word) - len(suffix) >= 3:
            word = word[: -len(suffix)]
            break
    return word[:-1] if len(word) > 3 and word[-1] == word[-2] else word


_OPPOSITES: dict[str, set[str]] = {}  # by their stems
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
    ("front", "back"),
    ("with", "without"),
    ("inner", "outer"),
    ("grows", "shrinks"),
    ("releases", "absorbs"),
    ("completely", "partly"),
    ("exothermic", "endothermic"),
    ("oxidation", "reduction"),
    ("ionic", "covalent"),
    ("breadth", "depth"),
    ("series", "parallel"),
    ("transverse", "longitudinal"),
):
    _OPPOSITES.setdefault(_stem(_one), set()).add(_stem(_other))
    _OPPOSITES.setdefault(_stem(_other), set()).add(_stem(_one))


def add_citations(answer: str, passages: Sequence[str], question: str = "") -> str:
    """``answer`` with ``[Source N]`` after the sentences that ``passages[N - 1]`` backs.

    If the model cited sources itself, its citations stay as they are, except those of
    sources that don't exist. Code, headings, tables and questions are left alone.
    """
    answer = _LABEL_RE.sub(r"\1", _PLACEHOLDER_RE.sub("", answer)).rstrip()
    if CITATION_RE.search(answer):
        return _drop_invalid(answer, len(passages))
    sources = [_source(p) for p in passages]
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
    return _best(sentence, [_source(p) for p in passages], _words(question))


# -- internals -------------------------------------------------------------------------


@dataclass(frozen=True)
class _Clause:
    words: frozenset[str]  # that carry meaning, without their endings
    all_words: frozenset[str]  # …and the rest
    negated: bool

    def contradicts(self, other: _Clause) -> bool:
        """Whether one says "more" where the other only says "fewer"."""
        if self.negated != other.negated and len(self.words & other.words) >= 2:
            return True
        return any(
            opposite in other.all_words
            and opposite not in self.all_words
            and word not in other.all_words
            for word in self.all_words
            for opposite in _OPPOSITES.get(word, ())
        )


@dataclass(frozen=True)
class _Statement:
    words: frozenset[str]
    numbers: frozenset[str]
    clauses: tuple[_Clause, ...]

    def contradicts(self, source: _Statement) -> bool:
        """Whether a clause says the opposite of the source's clause most like it.

        Whole sentences won't do: a source about strong and weak acids has every word of
        "a weak acid ionises completely".
        """
        for clause in self.clauses:
            shared = [len(clause.words & c.words) for c in source.clauses]
            closest = max(shared, default=0)
            if closest and any(
                clause.contradicts(c)
                for c, n in zip(source.clauses, shared, strict=True)
                if n == closest
            ):
                return True
        return False


@dataclass(frozen=True)
class _Source:
    sentences: list[_Statement]
    pairs: list[_Statement]  # of neighbouring sentences: answers often join two


def _drop_invalid(answer: str, count: int) -> str:
    def keep(match: re.Match[str]) -> str:
        numbers = [n for n in re.findall(r"\d+", match[1]) if 1 <= int(n) <= count]
        return f"[Source {', '.join(numbers)}]" if numbers else ""

    return CITATION_RE.sub(keep, answer).rstrip()


def _cite_line(line: str, sources: Sequence[_Source], asked: frozenset[str]) -> str:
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


def _best(sentence: str, sources: Iterable[_Source], asked: frozenset[str]) -> int | None:
    if sentence.rstrip("*_\"') ").endswith(("?", ":")):
        return None
    said = _statement(sentence)
    if len(said.words) < MIN_SHARED:
        return None
    best: tuple[float, int] | None = None
    for number, source in enumerate(sources, 1):
        coverage = _coverage(said, source, asked)
        if coverage and (best is None or coverage > best[0]):
            best = coverage, number
    return best[1] if best else None


def _coverage(said: _Statement, source: _Source, asked: frozenset[str]) -> float:
    """The share of the words that the source has where it backs them, or 0 if it doesn't."""

    def covered(statement: _Statement) -> float:
        return len(said.words & statement.words) / len(said.words)

    agreeing = [s for s in source.sentences if not said.contradicts(s)]
    # If the sentence most like this one says the opposite, no other can make up for it.
    against = max((covered(s) for s in source.sentences if s not in agreeing), default=0.0)
    if against >= MIN_AGAINST and against >= max(map(covered, agreeing), default=0.0):
        return 0.0
    best = 0.0
    for statement in (*agreeing, *(p for p in source.pairs if not said.contradicts(p))):
        shared = said.words & statement.words
        coverage = covered(statement)
        new = len(shared - asked)
        # Repeating the question's words proves little: "the weak acid reacts with the
        # buffer" has most of the words of a note on buffers, and none of its meaning.
        # So the passage must have all of the sentence, or the sentence a whole clause of it.
        complete = coverage == 1 or any(
            len(c.words) >= MIN_SHARED and c.words <= said.words for c in statement.clauses
        )
        if (
            coverage >= max(MIN_COVERAGE, best)
            and (new > FEW_NEW or complete)
            and len(shared) >= MIN_SHARED
            and new >= MIN_NEW
            and said.numbers <= statement.numbers
        ):
            best = coverage
    return best


def _source(passage: str) -> _Source:
    sentences = [s for line in passage.splitlines() for s, _ in _split(line) if s]
    return _Source(
        sentences=[_statement(s) for s in sentences],
        pairs=[_statement(f"{a} {b}") for a, b in pairwise(sentences)],
    )


def _statement(text: str) -> _Statement:
    return _Statement(
        words=_words(text),
        numbers=frozenset(_NUMBER_RE.findall(text)),
        clauses=tuple(_clause(part) for part in _CLAUSE_RE.split(text) if part.strip()),
    )


def _clause(text: str) -> _Clause:
    all_words = frozenset(_stem(w) for w in tokenize(text))
    return _Clause(
        words=_words(text) or all_words,  # "is not used up" has only small words
        all_words=all_words,
        negated=bool(_NEGATION_RE.search(text)),
    )


def _words(text: str) -> frozenset[str]:
    text = _LATEX_RE.sub(" ", text)
    return frozenset(
        _stem(w) for w in tokenize(text) if len(w) > 1 and w not in _STOPWORDS and not w.isdigit()
    )
