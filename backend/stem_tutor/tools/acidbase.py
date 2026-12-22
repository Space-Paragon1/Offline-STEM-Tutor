"""pH and pOH of strong and weak acids and bases at 25 °C.

Strong acids and bases dissociate fully. Weak ones are solved exactly with the
quadratic formula rather than the "x is small" shortcut, which the answer still
shows, because the shortcut is what students are taught and it fails for
concentrated or fairly strong weak acids. For very dilute solutions, the
water's own H⁺ and OH⁻ (Kw = 1.0 × 10⁻¹⁴) are included.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from math import log10, sqrt
from typing import Literal

from pydantic import BaseModel, Field, model_validator

from stem_tutor.core.types import Subject
from stem_tutor.tools.base import ToolResult
from stem_tutor.tools.formula import extract_formula
from stem_tutor.tools.numbers import NUMBER, to_float

KW = 1.0e-14
_SUPERSCRIPT = str.maketrans("0123456789-", "⁰¹²³⁴⁵⁶⁷⁸⁹⁻")


@dataclass(frozen=True)
class Electrolyte:
    name: str
    kind: Literal["acid", "base"]
    strong: bool
    count: int = 1  # H⁺ or OH⁻ released per formula unit (strong ones)
    k: float = 0.0  # Ka or Kb (weak ones)
    note: str = ""


# fmt: off
ELECTROLYTES: dict[str, Electrolyte] = {
    "HCl": Electrolyte("hydrochloric acid", "acid", True),
    "HBr": Electrolyte("hydrobromic acid", "acid", True),
    "HI": Electrolyte("hydroiodic acid", "acid", True),
    "HNO3": Electrolyte("nitric acid", "acid", True),
    "HClO4": Electrolyte("perchloric acid", "acid", True),
    "HClO3": Electrolyte("chloric acid", "acid", True),
    "H2SO4": Electrolyte("sulfuric acid", "acid", True, 2,
                         note="Assuming both protons fully dissociate; strictly the second "
                              "(Ka₂ ≈ 1.2 × 10⁻²) doesn't, so the true pH is slightly higher."),
    "LiOH": Electrolyte("lithium hydroxide", "base", True),
    "NaOH": Electrolyte("sodium hydroxide", "base", True),
    "KOH": Electrolyte("potassium hydroxide", "base", True),
    "RbOH": Electrolyte("rubidium hydroxide", "base", True),
    "CsOH": Electrolyte("caesium hydroxide", "base", True),
    "Ca(OH)2": Electrolyte("calcium hydroxide", "base", True, 2),
    "Sr(OH)2": Electrolyte("strontium hydroxide", "base", True, 2),
    "Ba(OH)2": Electrolyte("barium hydroxide", "base", True, 2),
    "CH3COOH": Electrolyte("acetic acid", "acid", False, k=1.8e-5),
    "HCOOH": Electrolyte("formic acid", "acid", False, k=1.8e-4),
    "HF": Electrolyte("hydrofluoric acid", "acid", False, k=6.8e-4),
    "HCN": Electrolyte("hydrocyanic acid", "acid", False, k=4.9e-10),
    "HNO2": Electrolyte("nitrous acid", "acid", False, k=4.5e-4),
    "HClO": Electrolyte("hypochlorous acid", "acid", False, k=3.0e-8),
    "C6H5COOH": Electrolyte("benzoic acid", "acid", False, k=6.3e-5),
    "C6H5OH": Electrolyte("phenol", "acid", False, k=1.0e-10),
    "H2CO3": Electrolyte("carbonic acid", "acid", False, k=4.3e-7,
                         note="Only the first dissociation (Ka₁) matters for the pH."),
    "NH3": Electrolyte("ammonia", "base", False, k=1.8e-5),
    "CH3NH2": Electrolyte("methylamine", "base", False, k=4.4e-4),
    "C5H5N": Electrolyte("pyridine", "base", False, k=1.7e-9),
    "C6H5NH2": Electrolyte("aniline", "base", False, k=4.3e-10),
}
# fmt: on

ALIASES = {"HC2H3O2": "CH3COOH", "CH3CO2H": "CH3COOH", "HOCl": "HClO", "HCO2H": "HCOOH"}
_BY_NAME = {e.name: f for f, e in ELECTROLYTES.items()} | {
    "ethanoic acid": "CH3COOH",
    "methanoic acid": "HCOOH",
    "sulphuric acid": "H2SO4",
    "caesium hydroxide": "CsOH",
    "cesium hydroxide": "CsOH",
}

_CONC_RE = re.compile(NUMBER + r"\s*(mM|M|mol\s*/\s*L|mol\s*L-1|mol\s*dm-3|mol/dm3)(?![A-Za-z])")
_K_RE = re.compile(r"\bK([ab])\s*(?:=|of|is)\s*" + NUMBER)
_ION_RE = re.compile(r"\[\s*(H\+|H3O\+|OH-|OH−)\s*\]\s*(?:=|of|is)\s*" + NUMBER, re.IGNORECASE)
# "pH = 3", "pH is 3" or "pH 3", but not "pH 0.1 M HCl", where the number is a concentration.
_GIVEN_P_RE = re.compile(
    r"\bp(OH|H)\s*(?:=|is)?\s*" + NUMBER + r"(?!\d|\.\d|\s*(?:mM|M|mol)\b)", re.IGNORECASE
)
_STRONG_RE = re.compile(r"\bstrong\s+(acid|base)\b", re.IGNORECASE)
_WEAK_RE = re.compile(r"\bweak\s+(acid|base)\b", re.IGNORECASE)


def lookup(species: str) -> tuple[str, Electrolyte] | None:
    key = species.strip()
    key = ALIASES.get(key, key)
    if key in ELECTROLYTES:
        return key, ELECTROLYTES[key]
    formula = _BY_NAME.get(key.lower())
    return (formula, ELECTROLYTES[formula]) if formula else None


def _fmt(x: float) -> str:
    return f"{x:.3g}"


def _sci(x: float) -> str:
    if 1e-3 <= x < 1e4:
        return _fmt(x)
    mantissa, exponent = f"{x:.2e}".split("e")
    return f"{mantissa} × 10{str(int(exponent)).translate(_SUPERSCRIPT)}"


class PHArgs(BaseModel):
    """What is known about the solution. Give a concentration with a species (or a
    Ka/Kb, or strength), or an ion concentration, or a pH/pOH."""

    concentration: float | None = Field(None, gt=0, description="Concentration in mol/L.")
    species: str | None = Field(
        None, max_length=60, description="Formula or name, e.g. HCl, CH3COOH, ammonia."
    )
    ka: float | None = Field(None, gt=0, description="Acid dissociation constant.")
    kb: float | None = Field(None, gt=0, description="Base dissociation constant.")
    strength: Literal["strong_acid", "strong_base"] | None = None
    hydronium: float | None = Field(None, gt=0, description="[H3O+] in mol/L.")
    hydroxide: float | None = Field(None, gt=0, description="[OH-] in mol/L.")
    ph: float | None = None
    poh: float | None = None

    @model_validator(mode="after")
    def _enough(self) -> PHArgs:
        direct = [self.hydronium, self.hydroxide, self.ph, self.poh]
        if sum(v is not None for v in direct) > 1:
            raise ValueError("give only one of hydronium, hydroxide, ph and poh")
        if not any(v is not None for v in direct) and self.concentration is None:
            raise ValueError("give a concentration, an ion concentration, or a pH")
        return self


def _strong(c_ion: float) -> tuple[float, bool]:
    """[ion] from a fully dissociated source, adding water's share when it matters."""
    with_water = c_ion / 2 + sqrt(c_ion * c_ion / 4 + KW)
    return with_water, c_ion < 1e-6


def solve(args: PHArgs) -> ToolResult:
    steps: list[str] = []
    notes: list[str] = []
    h: float

    if args.ph is not None:
        h = 10**-args.ph
        steps.append(f"[H₃O⁺] = 10^(−pH) = 10^(−{_fmt(args.ph)}) = {_sci(h)} M")
    elif args.poh is not None:
        oh = 10**-args.poh
        h = KW / oh
        steps.append(f"pH = 14.00 − pOH = {14 - args.poh:.2f}")
    elif args.hydronium is not None:
        h = args.hydronium
        steps.append(f"pH = −log[H₃O⁺] = −log({_sci(h)})")
    elif args.hydroxide is not None:
        h = KW / args.hydroxide
        poh = -log10(args.hydroxide)
        steps.append(f"pOH = −log[OH⁻] = −log({_sci(args.hydroxide)}) = {poh:.2f}")
        steps.append("pH = 14.00 − pOH")
    else:
        assert args.concentration is not None
        h, label = _from_solution(args, steps, notes)
        if label:
            steps.insert(0, label[0].upper() + label[1:])

    oh = KW / h
    ph, poh = -log10(h), -log10(oh)
    verdict = "acidic" if ph < 6.995 else "basic" if ph > 7.005 else "neutral"
    body = "\n".join(f"{i}. {s}" for i, s in enumerate(steps, start=1))
    extra = "\n\n" + "\n\n".join(notes) if notes else ""
    return ToolResult(
        f"pH = **{ph:.2f}** (pOH = {poh:.2f}), so the solution is {verdict}.\n\n"
        f"{body}\n\n"
        f"[H₃O⁺] = {_sci(h)} M, [OH⁻] = {_sci(oh)} M, and pH + pOH = 14.00 at 25 °C."
        f"{extra}",
        data={"ph": round(ph, 3), "poh": round(poh, 3), "hydronium": h, "hydroxide": oh},
    )


def _from_solution(args: PHArgs, steps: list[str], notes: list[str]) -> tuple[float, str]:
    c = args.concentration
    assert c is not None
    known = lookup(args.species) if args.species else None
    name = args.species or "the solution"
    if known:
        formula, info = known
        name = f"{formula} ({info.name})"
        if info.note:
            notes.append(info.note)
    else:
        info = None

    if args.ka is not None:
        info = Electrolyte(name, "acid", False, k=args.ka)
    elif args.kb is not None:
        info = Electrolyte(name, "base", False, k=args.kb)
    elif info is None and args.strength:
        kind: Literal["acid", "base"] = "acid" if args.strength == "strong_acid" else "base"
        info = Electrolyte(name, kind, True)
    if info is None:
        what = f"**{args.species}**" if args.species else "this solution"
        raise ValueError(
            f"I don't know whether {what} is a strong or weak acid or base. Tell me its Ka or "
            "Kb (e.g. `pH of 0.1 M HA with Ka = 1.8e-5`), or say *strong acid* / *strong base*."
        )

    ion = "H₃O⁺" if info.kind == "acid" else "OH⁻"
    if info.strong:
        total = c * info.count
        conc, dilute = _strong(total)
        times = f" × {info.count}" if info.count > 1 else ""
        label = f"{name} is a strong {info.kind}, so it dissociates completely."
        steps.append(f"[{ion}] = {_sci(c)} M{times} = {_sci(total)} M")
        if dilute:
            steps.append(
                f"This is so dilute that water's own ions matter: "
                f"[{ion}] = c/2 + √(c²/4 + Kw) = {_sci(conc)} M"
            )
    else:
        k = info.k
        kname = "Ka" if info.kind == "acid" else "Kb"
        label = f"{name} is a weak {info.kind} ({kname} = {_sci(k)})."
        x = (-k + sqrt(k * k + 4 * k * c)) / 2
        approx = sqrt(k * c)
        steps.append(f"{kname} = x² / ({_sci(c)} − x), where x = [{ion}]")
        steps.append(f"Solving the quadratic: x = {_sci(x)} M ({100 * x / c:.2g}% ionised)")
        if x / c < 0.05:
            steps.append(f"(The shortcut x ≈ √({kname}·c) = {_sci(approx)} M is fine here: <5%.)")
        else:
            steps.append(
                f"(The shortcut x ≈ √({kname}·c) = {_sci(approx)} M would be off: over 5% ionised.)"
            )
        conc, _ = _strong(x)
    if info.kind == "acid":
        steps.append(f"pH = −log[H₃O⁺] = −log({_sci(conc)})")
        return conc, label
    steps.append(f"pOH = −log[OH⁻] = −log({_sci(conc)}) = {-log10(conc):.2f}, pH = 14.00 − pOH")
    return KW / conc, label


class PHTool:
    name = "ph"
    description = (
        "Calculates pH and pOH for strong and weak acids and bases (with Ka/Kb), "
        "or from [H3O+], [OH-] or a given pH/pOH, at 25 °C."
    )
    subjects = frozenset({Subject.CHEM})
    args_model = PHArgs

    def matches(self, question: str) -> bool:
        return bool(re.search(r"\bp(oh|h)\b", question, re.IGNORECASE))

    def run(self, question: str) -> ToolResult:
        try:
            return solve(self._parse(question))
        except ValueError as e:
            return ToolResult(str(e))

    def invoke(self, args: PHArgs) -> ToolResult:
        return solve(args)

    @staticmethod
    def _parse(question: str) -> PHArgs:
        values: dict[str, object] = {}
        if m := _ION_RE.search(question):
            key = "hydroxide" if m.group(1).upper().startswith("OH") else "hydronium"
            values[key] = to_float(m.group(2))
        elif m := _GIVEN_P_RE.search(question):
            values["poh" if m.group(1).lower() == "oh" else "ph"] = to_float(m.group(2))
        elif m := _CONC_RE.search(question):
            factor = 1e-3 if m.group(2) == "mM" else 1.0
            values["concentration"] = to_float(m.group(1)) * factor
            if k := _K_RE.search(question):
                values["ka" if k.group(1) == "a" else "kb"] = to_float(k.group(2))
            lowered = question.lower()
            name = next((n for n in sorted(_BY_NAME, key=len, reverse=True) if n in lowered), None)
            species = _BY_NAME.get(name) if name else _species_in(question)
            if species:
                values["species"] = species
            if s := _STRONG_RE.search(question):
                values["strength"] = f"strong_{s.group(1).lower()}"
            elif _WEAK_RE.search(question) and "ka" not in values and "kb" not in values:
                raise ValueError("For a weak acid or base I need its Ka or Kb as well.")
        else:
            raise ValueError(
                "Give me a concentration and what's dissolved, e.g. `pH of 0.01 M HCl` or "
                "`pH of 0.1 M acetic acid`, or an ion concentration like `[H+] = 3.2e-4`."
            )
        return PHArgs.model_validate(values)


def _species_in(question: str) -> str | None:
    """A formula in the question, ignoring the M in '0.1 M'."""
    for token in re.findall(r"[A-Z][A-Za-z0-9()]*", question):
        found = lookup(token)
        if found:
            return found[0]
    return extract_formula(question)
