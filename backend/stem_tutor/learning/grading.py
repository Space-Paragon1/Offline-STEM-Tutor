"""Deterministic grading for multiple-choice, numeric and short-answer questions.

Nothing here calls the language model, so grades are instant, reproducible and
testable. Short answers use a keyword rubric, which is a deliberate trade-off:
it can't follow negation ("it is *not* resonance"), but it never hallucinates.
"""

from __future__ import annotations

import math
import re
from dataclasses import dataclass, field

from stem_tutor.learning.models import MultipleChoice, Numeric, Question, ShortAnswer
from stem_tutor.tools.physics.units import Unit, UnitError, parse_unit


@dataclass(frozen=True)
class Grade:
    correct: bool
    score: float  # 0.0 – 1.0
    feedback: str
    expected: str
    missing: list[str] = field(default_factory=list)


# ---------------------------------------------------------------------------
# Numbers and units
# ---------------------------------------------------------------------------

# Each family maps accepted spellings (normalised, see _norm_unit) to a factor
# that converts to the family's first, canonical unit.
_UNIT_FAMILIES: dict[str, dict[str, float]] = {
    "g/mol": {
        "g/mol": 1, "g mol-1": 1, "gmol-1": 1, "g mol^-1": 1, "kg/mol": 1000,
        "amu": 1, "u": 1, "da": 1,
    },
    "mol/L": {
        "mol/l": 1, "m": 1, "mol l-1": 1, "mol dm-3": 1, "mol/dm3": 1, "mol/dm^3": 1,
        "mmol/l": 1e-3, "mm": 1e-3,
    },
    "mol": {"mol": 1, "mole": 1, "moles": 1, "mmol": 1e-3},
    "g": {"g": 1, "gram": 1, "grams": 1, "mg": 1e-3, "kg": 1000},
    "L": {"l": 1, "litre": 1, "liter": 1, "litres": 1, "liters": 1, "ml": 1e-3, "cm3": 1e-3,
          "dm3": 1},
}  # fmt: skip

_NUMBER_RE = re.compile(r"[-+]?(?:\d+(?:\.\d*)?|\.\d+)(?:e[-+]?\d+)?", re.IGNORECASE)
_SCI_RE = re.compile(r"(\d)\s*(?:x|×|\*|·)\s*10\s*\^?\s*([-+]?\d+)", re.IGNORECASE)
_SUPERSCRIPTS = str.maketrans("⁰¹²³⁴⁵⁶⁷⁸⁹⁻", "0123456789-")


def _norm_unit(unit: str) -> str:
    u = unit.translate(_SUPERSCRIPTS).lower().replace("·", " ").replace("⋅", " ")
    u = re.sub(r"\s+", " ", u).strip(" .")
    return u


def _family(unit: str) -> str | None:
    norm = _norm_unit(unit)
    for name, spellings in _UNIT_FAMILIES.items():
        if norm in spellings or norm == _norm_unit(name):
            return name
    return None


def _factor(unit: str, family: str) -> float:
    norm = _norm_unit(unit)
    spellings = _UNIT_FAMILIES[family]
    return spellings.get(norm, 1.0)


def _physical(unit: str) -> Unit | None:
    try:
        return parse_unit(unit)
    except UnitError:
        return None


def _expected_physical(unit: str) -> Unit | None:
    """The unit of a question that isn't about amounts of substance.

    Those keep the looser spellings above, where "m" and "mM" are concentrations; here
    "m" is metres.
    """
    return _physical(unit) if unit == "m" or _family(unit) is None else None


def parse_quantity(text: str) -> tuple[float, str] | None:
    """Pull ``(value, unit)`` out of a free-text answer like ``"≈ 2.5 x 10^-3 mol/L"``."""
    t = text.strip().replace("−", "-").replace("–", "-")
    t = re.sub(r"(?<=\d),(?=\d{3}\b)", "", t)  # thousands separators
    t = t.replace(",", ".")  # decimal comma
    t = _SCI_RE.sub(r"\1e\2", t.translate(_SUPERSCRIPTS))
    match = _NUMBER_RE.search(t)
    if match is None:
        return None
    try:
        value = float(match.group())
    except ValueError:
        return None
    if not math.isfinite(value):
        return None
    return value, t[match.end() :].strip()


def _format_number(x: float) -> str:
    if x != 0 and (abs(x) < 1e-3 or abs(x) >= 1e6):
        return f"{x:.3e}"
    return f"{x:.4g}" if abs(x) < 100 else f"{x:.2f}".rstrip("0").rstrip(".")


def _grade_numeric(q: Numeric, answer: str) -> Grade:
    expected = f"{_format_number(q.answer)} {q.unit}".strip()
    parsed = parse_quantity(answer)
    if parsed is None:
        return Grade(False, 0.0, "I couldn't find a number in your answer.", expected)
    value, unit = parsed

    physical = _expected_physical(q.unit) if q.unit else None
    given = _physical(unit) if physical else None
    if physical and given:
        if given.dims != physical.dims:
            return Grade(
                False, 0.0,
                f"Those units ({unit}) measure something different; the answer is in {q.unit}.",
                expected,
            )  # fmt: skip
        value = physical.of(given.quantity(value))

    expected_family = _family(q.unit) if q.unit and physical is None else None
    if unit and expected_family is not None:
        given_family = _family(unit)
        if given_family is not None and given_family != expected_family:
            return Grade(
                False, 0.0,
                f"Those units ({unit}) measure something different; the answer is in {q.unit}.",
                expected,
            )  # fmt: skip
        if given_family == expected_family:
            value *= _factor(unit, expected_family) / _factor(q.unit, expected_family)

    allowed = max(q.tolerance * abs(q.answer), q.abs_tolerance)
    error = abs(value - q.answer)
    if error <= allowed:
        return Grade(True, 1.0, "Correct.", expected)
    if q.answer != 0 and error <= 0.1 * abs(q.answer):
        return Grade(
            False, 0.0, "Close, but outside the tolerance. Check your rounding and the "
            "values you used.", expected,
        )  # fmt: skip
    return Grade(False, 0.0, "Not quite.", expected)


# ---------------------------------------------------------------------------
# Multiple choice
# ---------------------------------------------------------------------------


def _grade_choice(q: MultipleChoice, answer: str) -> Grade:
    expected = q.options[q.answer]
    a = answer.strip()
    chosen: int | None = None
    if re.fullmatch(r"\d+", a):
        chosen = int(a)
    elif re.fullmatch(r"[a-fA-F]", a):
        chosen = ord(a.lower()) - ord("a")
    else:
        lowered = [o.strip().lower() for o in q.options]
        if a.lower() in lowered:
            chosen = lowered.index(a.lower())
    if chosen is None or not 0 <= chosen < len(q.options):
        return Grade(False, 0.0, "Pick one of the options.", expected)
    if chosen == q.answer:
        return Grade(True, 1.0, "Correct.", expected)
    return Grade(False, 0.0, "Not quite.", expected)


# ---------------------------------------------------------------------------
# Short answer
# ---------------------------------------------------------------------------


def _normalise_text(text: str) -> str:
    text = text.lower().replace("-", " ")
    text = re.sub(r"[^\w\s]", " ", text)
    return re.sub(r"\s+", " ", text).strip()


def _phrase_re(phrase: str) -> re.Pattern[str]:
    words = _normalise_text(phrase).split()
    return re.compile(r"\b" + r"\w*\s+".join(map(re.escape, words)) + r"\w*")


def _grade_short(q: ShortAnswer, answer: str) -> Grade:
    text = _normalise_text(answer)
    if not text:
        return Grade(False, 0.0, "Write a sentence or two.", q.sample_answer)
    total = sum(item.weight for item in q.rubric)
    earned = 0.0
    missing: list[str] = []
    for item in q.rubric:
        if any(_phrase_re(p).search(text) for p in item.any_of):
            earned += item.weight
        else:
            missing.append(item.feedback)
    score = earned / total
    correct = score >= q.pass_score
    if score == 1:
        feedback = "Correct: you covered every key idea."
    elif correct:
        feedback = "Good answer. To make it complete: " + " ".join(missing)
    else:
        feedback = "Not quite. " + " ".join(missing)
    return Grade(correct, round(score, 3), feedback, q.sample_answer, missing)


def grade(question: Question, answer: str) -> Grade:
    if isinstance(question, MultipleChoice):
        return _grade_choice(question, answer)
    if isinstance(question, Numeric):
        return _grade_numeric(question, answer)
    return _grade_short(question, answer)
