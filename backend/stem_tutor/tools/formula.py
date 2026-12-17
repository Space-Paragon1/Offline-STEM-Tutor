"""Chemical formula parsing and molar mass.

Supports nested groups with ``()`` and ``[]``, and hydrates written with ``·``,
``.``, ``*`` or ``•`` (e.g. ``CuSO4·5H2O``). Parsing is strict: any character
that is not part of a valid formula is an error, so ``"Can"`` is rejected
instead of being read as calcium.
"""

from __future__ import annotations

import re
from collections import Counter

from stem_tutor.tools.elements import ATOMIC_MASS, COMMON_NAMES


class FormulaError(ValueError):
    """The text is not a valid chemical formula."""


_TOKEN_RE = re.compile(r"[A-Z][a-z]?|\d+|[()\[\]]")
_HYDRATE_SPLIT_RE = re.compile(r"[·.*•]")
_LEADING_COEFF_RE = re.compile(r"^(\d+)(?=[A-Z(\[])")
_CLOSER_OF = {"(": ")", "[": "]"}


def _tokenize(part: str) -> list[str]:
    tokens: list[str] = []
    pos = 0
    for m in _TOKEN_RE.finditer(part):
        if m.start() != pos:
            raise FormulaError(f"Unexpected character {part[pos]!r} in formula {part!r}.")
        tokens.append(m.group())
        pos = m.end()
    if pos != len(part):
        raise FormulaError(f"Unexpected character {part[pos]!r} in formula {part!r}.")
    return tokens


def _parse_part(part: str) -> Counter[str]:
    coeff = 1
    m = _LEADING_COEFF_RE.match(part)
    if m:
        coeff = int(m.group(1))
        part = part[m.end() :]

    tokens = _tokenize(part)
    if not tokens:
        raise FormulaError("Empty formula.")

    stack: list[tuple[str, Counter[str]]] = [("", Counter())]
    i = 0
    while i < len(tokens):
        tok = tokens[i]
        i += 1

        if tok in _CLOSER_OF:
            stack.append((tok, Counter()))
            continue

        if tok in (")", "]"):
            opener, group = stack.pop() if len(stack) > 1 else ("", Counter())
            if not opener or _CLOSER_OF[opener] != tok:
                raise FormulaError(f"Unmatched {tok!r} in formula.")
            mult = 1
            if i < len(tokens) and tokens[i].isdigit():
                mult = int(tokens[i])
                i += 1
            for elem, n in group.items():
                stack[-1][1][elem] += n * mult
            continue

        if tok.isdigit():
            raise FormulaError(f"Unexpected number {tok!r}; counts must follow an element.")

        if tok not in ATOMIC_MASS:
            raise FormulaError(f"Unknown element {tok!r}.")
        count = 1
        if i < len(tokens) and tokens[i].isdigit():
            count = int(tokens[i])
            i += 1
        if count == 0:
            raise FormulaError(f"Element count for {tok!r} cannot be zero.")
        stack[-1][1][tok] += count

    if len(stack) != 1:
        raise FormulaError(f"Unclosed {stack[-1][0]!r} in formula.")

    result = stack[0][1]
    if coeff != 1:
        result = Counter({e: n * coeff for e, n in result.items()})
    return result


def parse_formula(formula: str) -> Counter[str]:
    """Return element counts, e.g. ``parse_formula("Ca(OH)2") == {"Ca": 1, "O": 2, "H": 2}``."""
    formula = formula.strip()
    if not formula:
        raise FormulaError("Empty formula.")
    total: Counter[str] = Counter()
    for part in _HYDRATE_SPLIT_RE.split(formula):
        if not part:
            raise FormulaError(f"Misplaced hydrate separator in {formula!r}.")
        total.update(_parse_part(part))
    return total


def molar_mass(formula: str) -> float:
    """Molar mass in g/mol."""
    return sum(ATOMIC_MASS[e] * n for e, n in parse_formula(formula).items())


def mass_breakdown(formula: str) -> list[tuple[str, int, float]]:
    """``(element, count, subtotal g/mol)`` in order of first appearance."""
    return [(e, n, ATOMIC_MASS[e] * n) for e, n in parse_formula(formula).items()]


# ---------------------------------------------------------------------------
# Finding a formula inside a natural-language question
# ---------------------------------------------------------------------------

_CANDIDATE_RE = re.compile(r"(?<![A-Za-z0-9])[0-9]*[A-Z(\[][A-Za-z0-9()\[\]·.*•]*")

# Valid element symbols that are also common English words at the start of a sentence.
_AMBIGUOUS_WORDS = {"I", "In", "He", "As", "At", "No", "Be", "B", "C", "N", "O", "S", "P", "U"}


def extract_formula(text: str) -> str | None:
    """Pick the most formula-like token from ``text``, or map a common name.

    Candidates must parse cleanly. Ties are broken by preferring tokens with
    digits or brackets, then tokens that are not also English words, then length.
    """
    best: tuple[tuple[bool, bool, int], str] | None = None
    for raw in _CANDIDATE_RE.findall(text):
        cand = raw.rstrip("·.*•")
        try:
            parse_formula(cand)
        except FormulaError:
            continue
        has_structure = any(c.isdigit() or c in "()[]" for c in cand)
        key = (has_structure, cand not in _AMBIGUOUS_WORDS, len(cand))
        if best is None or key > best[0]:
            best = (key, cand)

    if best is not None and (best[0][0] or best[0][1]):
        return best[1]

    lowered = text.lower()
    for name in sorted(COMMON_NAMES, key=len, reverse=True):
        if re.search(rf"\b{re.escape(name)}\b", lowered):
            return COMMON_NAMES[name]

    return best[1] if best is not None else None
