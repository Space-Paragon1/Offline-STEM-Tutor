"""Limiting reagent and theoretical yield.

The equation is balanced first (see :mod:`stem_tutor.tools.equations`), so the
student can write it with or without coefficients. The reactant with the
smallest moles ÷ coefficient runs out first and decides how much product forms.
"""

from __future__ import annotations

import re
from typing import Literal

from pydantic import BaseModel, Field

from stem_tutor.core.types import Subject
from stem_tutor.tools.base import ToolResult
from stem_tutor.tools.equations import _ARROW_RE, Species, balance
from stem_tutor.tools.formula import FormulaError, molar_mass, parse_formula
from stem_tutor.tools.numbers import NUMBER, to_float

Unit = Literal["g", "kg", "mg", "mol", "mmol"]

_TO_GRAMS = {"g": 1.0, "kg": 1000.0, "mg": 1e-3}
_TO_MOL = {"mol": 1.0, "mmol": 1e-3}
_UNIT_WORDS = {
    "gram": "g", "grams": "g", "kilogram": "kg", "kilograms": "kg", "milligrams": "mg",
    "mole": "mol", "moles": "mol", "mols": "mol", "millimoles": "mmol",
}  # fmt: skip

# "10 g of H2", "2.5 mol O2"
_AMOUNT_RE = re.compile(
    NUMBER + r"\s*(kilograms?|milligrams|millimoles|grams?|moles?|mols?|mmol|kg|mg|g)\s+(?:of\s+)?"
    r"([A-Z(\[][A-Za-z0-9()\[\]·]*)"
)
_TOPIC_RE = re.compile(r"\blimiting\b|\btheoretical yield\b|\bin excess\b|\bexcess rea", re.I)


class ReactantAmount(BaseModel):
    formula: str = Field(min_length=1, max_length=60, description="Reactant formula, e.g. 'H2'.")
    amount: float = Field(gt=0)
    unit: Unit = "g"


class LimitingReagentArgs(BaseModel):
    equation: str = Field(
        min_length=3,
        max_length=300,
        description="Reaction equation, balanced or not, e.g. 'N2 + H2 -> NH3'.",
    )
    amounts: list[ReactantAmount] = Field(
        min_length=1, max_length=8, description="How much of each reactant there is."
    )


def _fmt(x: float, digits: int = 4) -> str:
    return f"{x:.{digits}g}" if abs(x) < 1e6 else f"{x:.3e}"


def _find(formula: str, reactants: list[tuple[int, Species]]) -> int | None:
    try:
        atoms = dict(parse_formula(formula))
    except FormulaError as e:
        raise ValueError(f"I couldn't read **{formula}** as a formula: {e}") from e
    for i, (_, s) in enumerate(reactants):
        if s.text == formula:
            return i
    return next((i for i, (_, s) in enumerate(reactants) if s.atoms == atoms), None)


class LimitingReagentTool:
    name = "limiting_reagent"
    description = (
        "Finds the limiting reagent, the theoretical yield of each product and what is left "
        "over, from a reaction equation and the amounts of the reactants."
    )
    subjects = frozenset({Subject.CHEM})
    args_model = LimitingReagentArgs

    def matches(self, question: str) -> bool:
        return bool(_TOPIC_RE.search(question)) and bool(_ARROW_RE.search(question))

    def run(self, question: str) -> ToolResult:
        amounts = []
        for number, unit, formula in _AMOUNT_RE.findall(question):
            amounts.append(
                {
                    "formula": formula,
                    "amount": to_float(number),
                    "unit": _UNIT_WORDS.get(unit, unit),
                }
            )
        if not amounts:
            return ToolResult(
                "To find the limiting reagent, give me the equation and the amount of each "
                "reactant, e.g. `limiting reagent for N2 + H2 -> NH3 with 28 g N2 and 5 g H2`."
            )
        # "10 g of H2 + 80 g of O2 -> H2O": keep the formulas, drop the amounts.
        equation = _AMOUNT_RE.sub(lambda m: m.group(3), question)
        try:
            return self.invoke(
                LimitingReagentArgs.model_validate({"equation": equation[:300], "amounts": amounts})
            )
        except ValueError as e:
            return ToolResult(str(e))

    def invoke(self, args: LimitingReagentArgs) -> ToolResult:
        reaction = balance(args.equation)
        reactants, products = reaction.reactants, reaction.products
        if any(not s.atoms for _, s in reactants + products):
            raise ValueError("Use the full equation, not a half-equation with electrons.")

        moles: dict[int, float] = {}
        steps = [f"Balanced equation: {reaction}"]
        for a in args.amounts:
            i = _find(a.formula, reactants)
            if i is None:
                raise ValueError(f"**{a.formula}** isn't a reactant in {reaction}.")
            if i in moles:
                raise ValueError(f"**{a.formula}** is listed twice.")
            if a.unit in _TO_MOL:
                n = a.amount * _TO_MOL[a.unit]
                steps.append(f"n({a.formula}) = {_fmt(n)} mol")
            else:
                mm = molar_mass(a.formula)
                mass = a.amount * _TO_GRAMS[a.unit]
                n = mass / mm
                steps.append(f"n({a.formula}) = {_fmt(mass)} g ÷ {mm:.3f} g/mol = {_fmt(n)} mol")
            moles[i] = n
        missing = [s.text for i, (_, s) in enumerate(reactants) if i not in moles]
        if len(reactants) > 1 and len(moles) < 2:
            raise ValueError(
                f"I also need the amount of {' and '.join(missing)} to compare the reactants."
            )

        extents = {i: n / reactants[i][0] for i, n in moles.items()}
        for i, extent in extents.items():
            c, s = reactants[i]
            steps.append(f"{s.text}: {_fmt(moles[i])} mol ÷ {c} = {_fmt(extent)}")
        limit = min(extents, key=lambda i: extents[i])
        extent = extents[limit]
        # Amounts are measured, so "equal" means equal to within rounding of the inputs.
        exact = len(extents) > 1 and max(extents.values()) - extent <= 1e-3 * extent
        limiting = reactants[limit][1].text

        rows, yields = [], []
        for c, s in products:
            n = extent * c
            grams = None if s.charge else n * molar_mass(s.text)
            rows.append(f"| {s.text} | {_fmt(n)} | {_fmt(grams) if grams is not None else '–'} |")
            yields.append({"formula": s.text, "moles": n, "grams": grams})
        left, excess = [], []
        for i, n in moles.items():
            c, s = reactants[i]
            rest = 0.0 if exact or i == limit else n - extent * c
            if rest:
                in_grams = "" if s.charge else f" ({_fmt(rest * molar_mass(s.text))} g)"
                left.append(f"{_fmt(rest)} mol{in_grams} of {s.text}")
            excess.append({"formula": s.text, "moles": rest})

        if exact:
            head = "The reactants are in **exactly the right ratio**, so both run out together."
        else:
            head = f"**{limiting}** is the limiting reagent."
            steps.append(f"The smallest value is for {limiting}, so it runs out first.")
        note = f"\n\nLeft over: {', '.join(left)}." if left else ""
        if missing:
            note += f"\n\nThis assumes there is enough {' and '.join(missing)}."
        body = "\n".join(f"{i}. {s}" for i, s in enumerate(steps, 1))
        return ToolResult(
            f"{head}\n\n{body}\n\nTheoretical yield:\n\n"
            "| Product | Moles | Mass (g) |\n|---|---|---|\n" + "\n".join(rows) + note,
            data={
                "equation": str(reaction),
                "limiting_reagent": None if exact else limiting,
                "yields": yields,
                "excess": excess,
            },
        )
