"""The ideal gas law, PV = nRT: give any three of P, V, n and T to get the fourth."""

from __future__ import annotations

import contextlib
import re
from typing import Literal

from pydantic import BaseModel, Field, model_validator

from stem_tutor.core.types import Subject
from stem_tutor.tools.base import ToolResult
from stem_tutor.tools.formula import FormulaError, extract_formula, molar_mass
from stem_tutor.tools.numbers import NUMBER, to_float

R = 0.082057  # L·atm/(mol·K)
ZERO_C = 273.15

PressureUnit = Literal["atm", "kPa", "Pa", "bar", "mmHg", "torr", "psi"]
VolumeUnit = Literal["L", "mL", "m3"]
TemperatureUnit = Literal["K", "C"]

_TO_ATM: dict[str, float] = {
    "atm": 1.0,
    "kPa": 1 / 101.325,
    "Pa": 1 / 101_325,
    "bar": 1 / 1.01325,
    "mmHg": 1 / 760,
    "torr": 1 / 760,
    "psi": 1 / 14.6959,
}
_TO_L: dict[str, float] = {"L": 1.0, "mL": 1e-3, "m3": 1e3}

_PRESSURE_RE = re.compile(NUMBER + r"\s*(atm|kpa|pa|bar|mm\s?hg|torr|psi)\b", re.IGNORECASE)
_VOLUME_RE = re.compile(
    NUMBER + r"\s*(ml|millilit(?:er|re)s?|cm3|cm³|l|lit(?:er|re)s?|dm3|dm³|m3|m³)(?![a-z])",
    re.IGNORECASE,
)
_TEMP_RE = re.compile(
    NUMBER + r"\s*(°\s*c|º\s*c|degrees?\s*c(?:elsius)?|celsius|k(?:elvin)?)\b", re.IGNORECASE
)
_MOLES_RE = re.compile(NUMBER + r"\s*(mmol|mol|moles?)\b", re.IGNORECASE)
_MASS_RE = re.compile(NUMBER + r"\s*(mg|kg|g|grams?)\b", re.IGNORECASE)
_STP_RE = re.compile(r"\bstp\b", re.IGNORECASE)
_PV_RE = re.compile(r"\bpv\s*=\s*nrt\b", re.IGNORECASE)


def _fmt(x: float) -> str:
    return f"{x:.4g}"


def _k(t: float) -> str:
    """Temperatures keep two decimals, so 273.15 K isn't shown as 273.1 K."""
    return f"{t:.2f}".rstrip("0").rstrip(".")


class IdealGasArgs(BaseModel):
    """Give exactly three of pressure, volume, moles and temperature."""

    pressure: float | None = Field(None, gt=0)
    pressure_unit: PressureUnit = "atm"
    volume: float | None = Field(None, gt=0)
    volume_unit: VolumeUnit = "L"
    moles: float | None = Field(None, gt=0)
    temperature: float | None = None
    temperature_unit: TemperatureUnit = "K"

    @model_validator(mode="after")
    def _one_unknown(self) -> IdealGasArgs:
        given = [self.pressure, self.volume, self.moles, self.temperature]
        if sum(v is None for v in given) != 1:
            raise ValueError("give exactly three of pressure, volume, moles and temperature")
        if self.temperature is not None and self._kelvin() <= 0:
            raise ValueError("temperature must be above absolute zero")
        return self

    def _kelvin(self) -> float:
        assert self.temperature is not None
        return self.temperature + (ZERO_C if self.temperature_unit == "C" else 0.0)


def _norm_pressure(unit: str) -> PressureUnit:
    u = unit.lower().replace(" ", "")
    table: dict[str, PressureUnit] = {
        "atm": "atm", "kpa": "kPa", "pa": "Pa", "bar": "bar",
        "mmhg": "mmHg", "torr": "torr", "psi": "psi",
    }  # fmt: skip
    return table[u]


def _norm_volume(value: float, unit: str) -> tuple[float, VolumeUnit]:
    u = unit.lower()
    if u in ("ml", "cm3", "cm³") or u.startswith("millilit"):
        return value, "mL"
    if u in ("m3", "m³"):
        return value, "m3"
    return value, "L"


def solve(args: IdealGasArgs) -> ToolResult:
    steps: list[str] = []
    p = v = n = t = None
    if args.pressure is not None:
        p = args.pressure * _TO_ATM[args.pressure_unit]
        if args.pressure_unit != "atm":
            steps.append(f"P = {_fmt(args.pressure)} {args.pressure_unit} = {_fmt(p)} atm")
    if args.volume is not None:
        v = args.volume * _TO_L[args.volume_unit]
        if args.volume_unit != "L":
            steps.append(f"V = {_fmt(args.volume)} {args.volume_unit} = {_fmt(v)} L")
    if args.moles is not None:
        n = args.moles
    if args.temperature is not None:
        t = args._kelvin()
        if args.temperature_unit == "C":
            steps.append(f"T = {_fmt(args.temperature)} °C + 273.15 = {_k(t)} K")

    r = f"{R} L·atm/(mol·K)"
    if p is None:
        assert v is not None
        assert n is not None
        assert t is not None
        p = n * R * t / v
        steps.append(f"P = nRT / V = {_fmt(n)} mol × {r} × {_k(t)} K / {_fmt(v)} L")
        headline = f"P = **{_fmt(p)} atm** ({_fmt(p * 101.325)} kPa)"
        data = {"pressure": p, "unit": "atm"}
    elif v is None:
        assert n is not None
        assert t is not None
        v = n * R * t / p
        steps.append(f"V = nRT / P = {_fmt(n)} mol × {r} × {_k(t)} K / {_fmt(p)} atm")
        headline = f"V = **{_fmt(v)} L**"
        data = {"volume": v, "unit": "L"}
    elif n is None:
        assert t is not None
        n = p * v / (R * t)
        steps.append(f"n = PV / RT = {_fmt(p)} atm × {_fmt(v)} L / ({r} × {_k(t)} K)")
        headline = f"n = **{_fmt(n)} mol**"
        data = {"moles": n, "unit": "mol"}
    else:
        t = p * v / (n * R)
        steps.append(f"T = PV / nR = {_fmt(p)} atm × {_fmt(v)} L / ({_fmt(n)} mol × {r})")
        headline = f"T = **{_fmt(t)} K** ({_fmt(t - ZERO_C).replace('-', '−')} °C)"
        data = {"temperature": t, "unit": "K"}

    body = "\n".join(f"{i}. {s}" for i, s in enumerate(steps, start=1))
    return ToolResult(
        f"{headline}\n\n{body}\n\n"
        "Rearrange PV = nRT for the unknown, with P in atm, V in L and T in kelvin so the "
        "units match R.",
        data={k: round(val, 6) if isinstance(val, float) else val for k, val in data.items()},
    )


class IdealGasTool:
    name = "ideal_gas"
    description = (
        "Solves PV = nRT for pressure, volume, moles or temperature, converting units "
        "(atm, kPa, mmHg, bar; L, mL; K, °C) and showing each step."
    )
    subjects = frozenset({Subject.CHEM, Subject.PHYSICS})
    args_model = IdealGasArgs

    def matches(self, question: str) -> bool:
        q = question.lower()
        if "ideal gas" in q or _PV_RE.search(q):
            return True
        if "gas" not in q and not _STP_RE.search(q):
            return False
        found = sum(1 for rx in (_PRESSURE_RE, _VOLUME_RE, _TEMP_RE) if rx.search(question))
        if _MOLES_RE.search(question) or (_MASS_RE.search(question) and extract_formula(question)):
            found += 1
        return found + (2 if _STP_RE.search(q) else 0) >= 3

    def run(self, question: str) -> ToolResult:
        try:
            args, at_stp = self._parse(question)
            result = solve(args)
        except ValueError as e:
            return ToolResult(str(e))
        if at_stp:
            note = "At STP I'm using T = 273.15 K and P = 1 atm (older textbook convention)."
            return ToolResult(f"{result.answer}\n\n{note}", result.data)
        return result

    def invoke(self, args: IdealGasArgs) -> ToolResult:
        return solve(args)

    def _parse(self, question: str) -> tuple[IdealGasArgs, bool]:
        values: dict[str, object] = {}
        if m := _PRESSURE_RE.search(question):
            values["pressure"] = to_float(m.group(1))
            values["pressure_unit"] = _norm_pressure(m.group(2))
        if m := _VOLUME_RE.search(question):
            values["volume"], values["volume_unit"] = _norm_volume(to_float(m.group(1)), m.group(2))
        if m := _TEMP_RE.search(question):
            values["temperature"] = to_float(m.group(1))
            values["temperature_unit"] = "K" if m.group(2).lower().startswith("k") else "C"
        if m := _MOLES_RE.search(question):
            factor = 1e-3 if m.group(2).lower() == "mmol" else 1.0
            values["moles"] = to_float(m.group(1)) * factor
        elif m := _MASS_RE.search(question):
            formula = extract_formula(question)
            if formula:
                grams = to_float(m.group(1)) * {"mg": 1e-3, "kg": 1e3}.get(m.group(2).lower(), 1)
                with contextlib.suppress(FormulaError):
                    values["moles"] = grams / molar_mass(formula)
        at_stp = bool(_STP_RE.search(question))
        if at_stp:
            values.setdefault("pressure", 1.0)
            values.setdefault("temperature", ZERO_C)
        unknowns = [k for k in ("pressure", "volume", "moles", "temperature") if k not in values]
        if len(unknowns) != 1:
            raise ValueError(
                "For PV = nRT I need exactly three of **pressure**, **volume**, **amount** (mol) "
                "and **temperature**, e.g. `volume of 2 mol of an ideal gas at 1 atm and 300 K`."
            )
        return IdealGasArgs.model_validate(values), at_stp
