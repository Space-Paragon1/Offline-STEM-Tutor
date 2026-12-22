"""Deterministic chemistry tools. Answers show their working, like a tutor would."""

from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Literal

from pydantic import BaseModel, Field, model_validator

from stem_tutor.core.types import Subject
from stem_tutor.tools.base import ToolResult
from stem_tutor.tools.formula import FormulaError, extract_formula, mass_breakdown, molar_mass

_NUM = r"(\d+(?:\.\d+)?(?:[eE][-+]?\d+)?|\.\d+)"

_MOLES_RE = re.compile(_NUM + r"\s*(mmol|mol|moles?)\b", re.IGNORECASE)
_MASS_RE = re.compile(_NUM + r"\s*(mg|kg|g|grams?)\b", re.IGNORECASE)
_VOLUME_RE = re.compile(
    _NUM + r"\s*(ml|millilit(?:er|re)s?|cm3|l|lit(?:er|re)s?|dm3)\b", re.IGNORECASE
)

_ONE_MOLE_RE = re.compile(
    r"\b(?:mass|weight|grams?)\b(?: \w+){0,2} (?:in|of) (?:a|one|1) (?:mole|mol)\b"
)

_TO_MOL = {"mmol": 1e-3, "mol": 1.0, "mole": 1.0, "moles": 1.0}
_TO_GRAMS = {"mg": 1e-3, "g": 1.0, "gram": 1.0, "grams": 1.0, "kg": 1e3}


def _liters_factor(unit: str) -> float:
    u = unit.lower()
    if u in ("ml", "cm3") or u.startswith("millilit"):
        return 1e-3
    return 1.0


def _fmt(x: float, sig: int = 4) -> str:
    return f"{x:.{sig}g}"


@dataclass(frozen=True)
class Quantity:
    value: float
    unit: str


def find_quantity(pattern: re.Pattern[str], text: str) -> Quantity | None:
    m = pattern.search(text)
    return Quantity(float(m.group(1)), m.group(2)) if m else None


class MolarMassArgs(BaseModel):
    formula: str = Field(
        min_length=1, max_length=100, description="A chemical formula, e.g. Ca(OH)2 or CuSO4·5H2O."
    )


class MolarMassTool:
    name = "molar_mass"
    description = "Computes the molar mass of a chemical formula, with a per-element breakdown."
    subjects = frozenset({Subject.CHEM})
    args_model = MolarMassArgs

    def matches(self, question: str) -> bool:
        q = question.lower()
        if "molar mass" in q or "molecular weight" in q or "formula mass" in q:
            return True
        return bool(_ONE_MOLE_RE.search(q)) and extract_formula(question) is not None

    def run(self, question: str) -> ToolResult:
        formula = extract_formula(question)
        if not formula:
            return ToolResult(
                "Tell me the chemical formula, for example *molar mass of H2SO4* or "
                "*molar mass of Ca(OH)2*."
            )
        try:
            return self._answer(formula)
        except ValueError as e:
            return ToolResult(str(e))

    def invoke(self, args: MolarMassArgs) -> ToolResult:
        return self._answer(args.formula.strip())

    @staticmethod
    def _answer(formula: str) -> ToolResult:
        try:
            total = molar_mass(formula)
            rows = mass_breakdown(formula)
        except FormulaError as e:
            raise ValueError(f"I couldn't read **{formula}** as a formula: {e}") from e

        table = "\n".join(
            f"| {elem} | {count} | {sub / count:.3f} | {sub:.3f} |" for elem, count, sub in rows
        )
        return ToolResult(
            f"The molar mass of **{formula}** is **{total:.3f} g/mol**.\n\n"
            "| Element | Count | Atomic mass (g/mol) | Subtotal (g/mol) |\n"
            "|---|---|---|---|\n"
            f"{table}\n\n"
            "Add up each element's atomic mass times how many atoms of it are in the formula.",
            data={"formula": formula, "molar_mass": round(total, 4), "unit": "g/mol"},
        )


class MolarityArgs(BaseModel):
    volume: float = Field(gt=0, description="Volume of the solution.")
    volume_unit: Literal["mL", "L"] = "mL"
    moles: float | None = Field(None, gt=0, description="Amount of solute in mol.")
    mass_g: float | None = Field(None, gt=0, description="Mass of solute in grams.")
    formula: str | None = Field(None, max_length=100, description="Solute formula (with mass_g).")

    @model_validator(mode="after")
    def _needs_amount(self) -> MolarityArgs:
        if self.moles is None and (self.mass_g is None or not self.formula):
            raise ValueError("give either moles, or mass_g and formula")
        return self


class MolarityTool:
    name = "molarity"
    description = "Computes molarity from moles and volume, or from mass, formula and volume."
    subjects = frozenset({Subject.CHEM})
    args_model = MolarityArgs

    def matches(self, question: str) -> bool:
        q = question.lower()
        if "molarity" in q or "molar concentration" in q:
            return True
        # "The concentration when 5 g of NaCl is made up to 1 L". A dilution or a
        # concentration that is already known (mol/L) is a different problem.
        return (
            "concentration" in q
            and "dilut" not in q
            and "mol/" not in q
            and _VOLUME_RE.search(q) is not None
            and (_MASS_RE.search(q) or _MOLES_RE.search(q)) is not None
        )

    def run(self, question: str) -> ToolResult:
        volume = find_quantity(_VOLUME_RE, question)
        moles = find_quantity(_MOLES_RE, question)
        mass = find_quantity(_MASS_RE, question)

        if volume is None or (moles is None and mass is None):
            return ToolResult(
                "To work out molarity, give me either:\n"
                "- **moles and volume**, e.g. `0.5 mol in 250 mL`, or\n"
                "- **mass, formula and volume**, e.g. `10 g NaCl in 500 mL`"
            )
        formula = None
        if moles is None:
            formula = extract_formula(question)
            if not formula:
                return ToolResult(
                    "I found a mass but no formula. Which substance is it? "
                    "For example `10 g NaCl in 500 mL`."
                )
        try:
            return _solve_molarity(volume, moles, mass, formula)
        except ValueError as e:
            return ToolResult(str(e))

    def invoke(self, args: MolarityArgs) -> ToolResult:
        volume = Quantity(args.volume, args.volume_unit)
        moles = Quantity(args.moles, "mol") if args.moles is not None else None
        mass = Quantity(args.mass_g, "g") if args.mass_g is not None else None
        return _solve_molarity(volume, moles, mass, args.formula)


def _solve_molarity(
    volume: Quantity, moles: Quantity | None, mass: Quantity | None, formula: str | None
) -> ToolResult:
    liters = volume.value * _liters_factor(volume.unit)
    if liters <= 0:
        raise ValueError("The volume must be greater than zero.")

    steps: list[str] = []
    if volume.unit.lower() != "l":
        steps.append(f"V = {_fmt(volume.value)} {volume.unit} = {_fmt(liters)} L")

    if moles is not None:
        n = moles.value * _TO_MOL[moles.unit.lower()]
        if moles.unit.lower() == "mmol":
            steps.append(f"n = {_fmt(moles.value)} mmol = {_fmt(n)} mol")
        else:
            steps.append(f"n = {_fmt(n)} mol")
    else:
        assert mass is not None
        assert formula
        try:
            mm = molar_mass(formula)
        except FormulaError as e:
            raise ValueError(f"I couldn't read **{formula}** as a formula: {e}") from e
        grams = mass.value * _TO_GRAMS[mass.unit.lower()]
        n = grams / mm
        steps.append(f"M({formula}) = {mm:.3f} g/mol")
        steps.append(f"n = m / M = {_fmt(grams)} g / {mm:.3f} g/mol = {_fmt(n)} mol")

    molarity = n / liters
    steps.append(f"c = n / V = {_fmt(n)} mol / {_fmt(liters)} L = **{_fmt(molarity)} M**")

    body = "\n".join(f"{i}. {s}" for i, s in enumerate(steps, start=1))
    return ToolResult(
        f"The molarity is **{_fmt(molarity)} mol/L**.\n\n{body}",
        data={"molarity": float(_fmt(molarity, 6)), "moles": float(_fmt(n, 6)), "unit": "mol/L"},
    )
