"""Balancing chemical equations with exact linear algebra.

Each element (and the electric charge, for ionic equations) gives one linear
equation: atoms on the left equal atoms on the right. The coefficients are the
null space of that matrix, found by Gaussian elimination over rational numbers,
so there is no floating-point rounding. A one-dimensional null space with all
entries of one sign is a unique balanced equation; anything else means the
species can't be balanced as written, or can be balanced in more than one way.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from fractions import Fraction
from math import gcd, lcm

from pydantic import BaseModel, Field

from stem_tutor.core.types import Subject
from stem_tutor.tools.base import ToolResult
from stem_tutor.tools.formula import FormulaError, parse_formula

_ARROW_RE = re.compile(r"\s*(?:<=>|<->|<-->|⇌|⟷|-+>|=+>|→|⟶|⇒|=)\s*")
_CHARGE_RE = re.compile(r"\^\s*(\d*)\s*([+-])")
_STATE_RE = re.compile(r"\s*\((?:s|l|g|aq)\)\s*$", re.IGNORECASE)
_COEFF_RE = re.compile(r"^(\d+)\s*(?=[A-Z(\[e])")
_TRAILING_PUNCT = "?.!,;:"
_CHARGE = "charge"


class BalanceError(ValueError):
    pass


@dataclass(frozen=True)
class Species:
    text: str  # as the student wrote it, without coefficient or state symbol
    atoms: dict[str, int]
    charge: int


@dataclass(frozen=True)
class Balanced:
    reactants: list[tuple[int, Species]]
    products: list[tuple[int, Species]]

    def __str__(self) -> str:
        def side(terms: list[tuple[int, Species]]) -> str:
            return " + ".join(f"{c} {s.text}" if c != 1 else s.text for c, s in terms)

        return f"{side(self.reactants)} → {side(self.products)}"


def _parse_species(raw: str) -> Species:
    text = _STATE_RE.sub("", raw.strip())
    text = _COEFF_RE.sub("", text).strip()
    if not text:
        raise BalanceError("There's an empty term in the equation.")
    charge = 0
    m = _CHARGE_RE.search(text)
    if m:
        size = int(m.group(1) or 1)
        charge = size if m.group(2) == "+" else -size
        formula = text[: m.start()].strip()
    else:
        formula = text
    if formula == "e":  # an electron, e^- in half-equations
        return Species(text, {}, charge or -1)
    try:
        atoms = dict(parse_formula(formula))
    except FormulaError as e:
        raise BalanceError(f"I couldn't read **{text}** as a formula: {e}") from e
    return Species(text, atoms, charge)


def _split_side(side: str) -> list[str]:
    # Hide charges like Fe^3+ so their "+" isn't read as a separator.
    hidden = _CHARGE_RE.sub(lambda m: f"^{m.group(1)}{'p' if m.group(2) == '+' else 'm'}", side)
    parts = [p.strip() for p in hidden.split("+")]
    return [re.sub(r"\^(\d*)([pm])", lambda m: f"^{m.group(1)}{'+-'[m.group(2) == 'm']}", p)
            for p in parts]  # fmt: skip


def parse_equation(equation: str) -> tuple[list[Species], list[Species]]:
    """Split ``"Fe + O2 -> Fe2O3"`` into reactant and product species."""
    sides = _ARROW_RE.split(equation.strip(), maxsplit=1)
    if len(sides) != 2 or not sides[0].strip() or not sides[1].strip():
        raise BalanceError(
            "Write the equation with an arrow between the two sides, e.g. `Fe + O2 -> Fe2O3`."
        )
    left, right = _split_side(sides[0]), _split_side(sides[1])
    # Drop words before the first species ("Balance Fe + O2") and after the last.
    left[0] = _STATE_RE.sub("", left[0])
    left[0] = left[0].split()[-1] if left[0].split() else left[0]
    right[-1] = right[-1].split()[0] if right[-1].split() else right[-1]
    right[-1] = right[-1].rstrip(_TRAILING_PUNCT)
    if _ARROW_RE.search(sides[1]):
        raise BalanceError("The equation has more than one arrow.")
    return [_parse_species(s) for s in left], [_parse_species(s) for s in right]


def _null_space(matrix: list[list[Fraction]], n: int) -> list[list[Fraction]]:
    """Basis of {x : Ax = 0} by reduced row echelon form over the rationals."""
    rows = [row[:] for row in matrix]
    pivots: list[int] = []
    r = 0
    for c in range(n):
        pivot = next((i for i in range(r, len(rows)) if rows[i][c] != 0), None)
        if pivot is None:
            continue
        rows[r], rows[pivot] = rows[pivot], rows[r]
        lead = rows[r][c]
        rows[r] = [v / lead for v in rows[r]]
        for i in range(len(rows)):
            if i != r and rows[i][c] != 0:
                factor = rows[i][c]
                rows[i] = [a - factor * b for a, b in zip(rows[i], rows[r], strict=True)]
        pivots.append(c)
        r += 1
        if r == len(rows):
            break
    basis = []
    for free in (c for c in range(n) if c not in pivots):
        vec = [Fraction(0)] * n
        vec[free] = Fraction(1)
        for row_i, pc in enumerate(pivots):
            vec[pc] = -rows[row_i][free]
        basis.append(vec)
    return basis


def balance(equation: str) -> Balanced:
    reactants, products = parse_equation(equation)
    species = reactants + products
    keys = sorted({e for s in species for e in s.atoms})
    if any(s.charge for s in species):
        keys.append(_CHARGE)
    sign = [1] * len(reactants) + [-1] * len(products)

    def count(s: Species, key: str) -> int:
        return s.charge if key == _CHARGE else s.atoms.get(key, 0)

    matrix = [
        [Fraction(sg * count(s, key)) for s, sg in zip(species, sign, strict=True)] for key in keys
    ]
    basis = _null_space(matrix, len(species))
    if not basis:
        missing = _unbalanceable_hint(reactants, products)
        raise BalanceError(f"This equation can't be balanced as written. {missing}".strip())
    if len(basis) > 1:
        raise BalanceError(
            "This equation can be balanced in more than one way, so it's probably two "
            "reactions written as one. Split it into separate reactions and balance each."
        )
    vec = basis[0]
    if all(v <= 0 for v in vec):
        vec = [-v for v in vec]
    if any(v <= 0 for v in vec):
        raise BalanceError(
            "No set of positive coefficients balances this. Check that every species is on "
            "the right side of the arrow."
        )
    scale = lcm(*(v.denominator for v in vec))
    ints = [int(v * scale) for v in vec]
    divisor = gcd(*ints)
    ints = [i // divisor for i in ints]
    k = len(reactants)
    return Balanced(
        list(zip(ints[:k], reactants, strict=True)), list(zip(ints[k:], products, strict=True))
    )


def _unbalanceable_hint(reactants: list[Species], products: list[Species]) -> str:
    left = {e for s in reactants for e in s.atoms}
    right = {e for s in products for e in s.atoms}
    only_left, only_right = sorted(left - right), sorted(right - left)
    if only_left:
        return f"{', '.join(only_left)} appears only on the left."
    if only_right:
        return f"{', '.join(only_right)} appears only on the right."
    return "Check the formulas for typos."


class BalanceArgs(BaseModel):
    equation: str = Field(
        min_length=3,
        max_length=300,
        description="Unbalanced equation, e.g. 'C3H8 + O2 -> CO2 + H2O'. Write charges as Fe^3+.",
    )


class BalanceTool:
    name = "balance_equation"
    description = (
        "Balances a chemical equation, including ionic equations, and shows that atoms "
        "and charge are conserved."
    )
    subjects = frozenset({Subject.CHEM})
    args_model = BalanceArgs

    def matches(self, question: str) -> bool:
        return "balanc" in question.lower() and bool(_ARROW_RE.search(question))

    def run(self, question: str) -> ToolResult:
        # "Balance the equation: Fe + O2 -> Fe2O3" — the equation follows the colon.
        equation = question.split(":", 1)[1] if ":" in question else question
        try:
            return self.invoke(BalanceArgs(equation=equation))
        except ValueError as e:
            return ToolResult(str(e))

    def invoke(self, args: BalanceArgs) -> ToolResult:
        result = balance(args.equation)
        terms = result.reactants + result.products
        keys = sorted({e for _, s in terms for e in s.atoms})
        rows = []
        for key in keys:
            left = sum(c * s.atoms.get(key, 0) for c, s in result.reactants)
            right = sum(c * s.atoms.get(key, 0) for c, s in result.products)
            rows.append(f"| {key} | {left} | {right} |")
        if any(s.charge for _, s in terms):
            left = sum(c * s.charge for c, s in result.reactants)
            right = sum(c * s.charge for c, s in result.products)
            rows.append(f"| charge | {left:+d} | {right:+d} |")
        table = "\n".join(rows)
        return ToolResult(
            f"**{result}**\n\n"
            "| | Left | Right |\n|---|---|---|\n"
            f"{table}\n\n"
            "Every element gives one equation (atoms on the left = atoms on the right). "
            "Solving them together gives the smallest whole-number coefficients.",
            data={
                "balanced": str(result),
                "reactants": [{"species": s.text, "coefficient": c} for c, s in result.reactants],
                "products": [{"species": s.text, "coefficient": c} for c, s in result.products],
            },
        )
