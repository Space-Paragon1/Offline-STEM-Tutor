"""Radioactive decay: N = N₀ · (½)^(t / t½). Give any three values to get the fourth."""

from __future__ import annotations

import math
import re

from pydantic import BaseModel, Field, model_validator
from stem_tutor.core.types import Subject
from stem_tutor.tools import ToolResult

__all__ = ["HalfLifeArgs", "HalfLifeTool"]

_NUM = r"(\d+(?:\.\d+)?(?:[eE][-+]?\d+)?)"
_TIME = r"(s|seconds?|min(?:utes?)?|h(?:ours?)?|days?|y(?:ears?)?|yr)"
_HALF_LIFE_RE = re.compile(rf"half[- ]life\s*(?:of|is|=)?\s*{_NUM}\s*{_TIME}\b", re.IGNORECASE)
_AFTER_RE = re.compile(rf"\b(?:after|in)\s*{_NUM}\s*{_TIME}\b", re.IGNORECASE)
_AMOUNT_RE = re.compile(rf"{_NUM}\s*(%|percent|g|mg|kg|atoms|mol)\b", re.IGNORECASE)


class HalfLifeArgs(BaseModel):
    """Give exactly three of the four; times share whatever unit you use."""

    initial: float | None = Field(None, gt=0, description="Starting amount N₀.")
    remaining: float | None = Field(None, gt=0, description="Amount left, N.")
    half_life: float | None = Field(None, gt=0, description="Half-life t½.")
    time: float | None = Field(None, ge=0, description="Time elapsed t.")
    time_unit: str = Field("years", max_length=20, description="Unit of half_life and time.")

    @model_validator(mode="after")
    def _three_of_four(self) -> HalfLifeArgs:
        values = (self.initial, self.remaining, self.half_life, self.time)
        if sum(v is None for v in values) != 1:
            raise ValueError("give exactly three of initial, remaining, half_life and time")
        if self.initial and self.remaining and self.remaining > self.initial:
            raise ValueError("remaining can't be more than initial for radioactive decay")
        return self


class HalfLifeTool:
    name = "half_life"
    description = (
        "Radioactive decay with N = N₀(½)^(t/t½): finds the amount left, the starting amount, "
        "the time taken or the half-life, from the other three."
    )
    subjects = frozenset({Subject.CHEM})
    args_model = HalfLifeArgs

    def matches(self, question: str) -> bool:
        return bool(re.search(r"half[- ]life", question, re.IGNORECASE))

    def run(self, question: str) -> ToolResult:
        values: dict[str, object] = {}
        if m := _HALF_LIFE_RE.search(question):
            values["half_life"], values["time_unit"] = float(m.group(1)), m.group(2)
        if m := _AFTER_RE.search(question):
            values["time"] = float(m.group(1))
        amounts = [float(m.group(1)) for m in _AMOUNT_RE.finditer(question)]
        if amounts:
            values["initial"] = amounts[0]
        if len(amounts) > 1:
            values["remaining"] = amounts[1]
        try:
            return self.invoke(HalfLifeArgs.model_validate(values))
        except ValueError:
            return ToolResult(
                "For half-life problems give three of: the starting amount, the amount left, "
                "the half-life and the time, e.g. *half-life of 5730 years, 100 g, after "
                "11460 years*."
            )

    def invoke(self, args: HalfLifeArgs) -> ToolResult:
        n0, n, t_half, t = args.initial, args.remaining, args.half_life, args.time
        unit = args.time_unit
        # The validator guarantees exactly one of the four is missing.
        if n is None:
            assert n0 is not None
            assert t is not None
            assert t_half is not None
            n = n0 * 0.5 ** (t / t_half)
            answer = f"Amount left: **{n:.4g}**"
            step = f"N = N₀ · (½)^(t/t½) = {n0:g} × (½)^({t:g}/{t_half:g}) = {n:.4g}"
        elif n0 is None:
            assert t is not None
            assert t_half is not None
            n0 = n / 0.5 ** (t / t_half)
            answer = f"Starting amount: **{n0:.4g}**"
            step = f"N₀ = N / (½)^(t/t½) = {n:g} / (½)^({t:g}/{t_half:g}) = {n0:.4g}"
        elif t is None:
            assert t_half is not None
            t = t_half * math.log2(n0 / n)
            answer = f"Time: **{t:.4g} {unit}**"
            step = f"t = t½ · log₂(N₀/N) = {t_half:g} × log₂({n0:g}/{n:g}) = {t:.4g} {unit}"
        else:
            if n == n0:
                raise ValueError("with nothing decayed, the half-life can't be found")
            t_half = t / math.log2(n0 / n)
            answer = f"Half-life: **{t_half:.4g} {unit}**"
            step = f"t½ = t / log₂(N₀/N) = {t:g} / log₂({n0:g}/{n:g}) = {t_half:.4g} {unit}"
        halves = t / t_half
        return ToolResult(
            f"{answer}\n\n1. {step}\n2. That is {halves:.3g} half-lives: each one halves "
            "what's left.",
            data={"initial": n0, "remaining": n, "half_life": t_half, "time": t, "unit": unit},
        )
