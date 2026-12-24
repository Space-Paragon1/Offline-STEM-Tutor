"""Finds the formulas that lead from what is given to what is asked.

Often one is enough. "A 1000 kg car reaches 20 m/s from rest in 10 s. What force?" needs
two: the acceleration first, then the force.

An answer is only given if it uses everything that is known, because a number left over
usually means the question was misread. If several equally short ways exist, they must
agree.
"""

from __future__ import annotations

import math
from collections.abc import Iterator, Mapping
from dataclasses import dataclass

from stem_tutor.tools.physics.formulas import (
    FORMULAS,
    VARIABLES,
    Formula,
    evaluate,
    variables_in,
    write,
)
from stem_tutor.tools.physics.units import Quantity, UnitError

MAX_STEPS = 3
# Going against the motion makes these negative. Anything else has to be positive.
_SIGNED = frozenset({"acceleration", "force", "impulse", "temperature_change"})


class SolveError(ValueError):
    pass


@dataclass(frozen=True)
class Step:
    find: str
    expression: str
    value: Quantity


@dataclass(frozen=True)
class Solution:
    steps: tuple[Step, ...]

    @property
    def value(self) -> Quantity:
        return self.steps[-1].value


def number(x: float) -> str:
    """Four significant figures, or up to six when that is exact."""
    if x == 0:
        return "0"
    exact = float(f"{x:.6g}")
    rounded = exact if math.isclose(exact, x, rel_tol=1e-12) else float(f"{x:.4g}")
    if 1e-3 <= abs(x) < 1e7:
        text = f"{rounded:.10f}".rstrip("0").rstrip(".")
    else:
        mantissa, exponent = f"{rounded:.5e}".split("e")
        power = str(int(exponent)).translate(str.maketrans("0123456789-", "⁰¹²³⁴⁵⁶⁷⁸⁹⁻"))
        text = f"{mantissa.rstrip('0').rstrip('.')} × 10{power}"
    return text.replace("-", "−")


def show(variable: str, value: Quantity) -> str:
    return f"{number(value.value)} {VARIABLES[variable].unit}"


def _allowed(formula: Formula, about: frozenset[str]) -> bool:
    return not formula.needs or formula.needs in about


def _in_motion(formula: Formula) -> Formula:
    """While something speeds up there are two speeds, and "speed" is the one at the end."""
    if "speed" not in formula.variables or formula.needs == "steady":
        return formula

    def rename(text: str) -> str:
        return text if text.endswith("_speed") else text.replace("speed", "final_speed")

    return Formula(
        {rename(k): e.replace("speed", "final_speed") for k, e in formula.solved.items()},
        formula.needs,
    )


def _paths(
    find: str, known: Mapping[str, Quantity], formulas: tuple[Formula, ...], steps: int
) -> Iterator[tuple[Step, ...]]:
    """Every chain of exactly ``steps`` formulas that ends in ``find``."""
    for formula in formulas:
        unknown = formula.variables - known.keys()
        if len(unknown) != 1:
            continue
        (target,) = unknown
        if (steps == 1) != (target == find):
            continue
        expression = formula.solved[target]
        try:
            value = evaluate(expression, known)
        except UnitError:
            continue
        if not math.isfinite(value.value) or value.dims != VARIABLES[target].dims:
            continue
        if value.value < 0 and target not in _SIGNED:
            continue
        step = Step(target, expression, value)
        if steps == 1:
            yield (step,)
        else:
            for rest in _paths(find, {**known, target: value}, formulas, steps - 1):
                yield (step, *rest)


def _uses_everything(path: tuple[Step, ...], given: frozenset[str]) -> bool:
    """Every given value and every earlier step's result is needed."""
    used = frozenset[str]().union(*(variables_in(s.expression) for s in path))
    return given <= used and all(s.find in used for s in path[:-1])


def solve(
    find: str,
    known: Mapping[str, Quantity],
    about: frozenset[str] = frozenset(),
    optional: frozenset[str] = frozenset(),
) -> Solution:
    """The shortest way from ``known`` to ``find``.

    ``about`` switches on formulas that only fit some questions, and ``optional`` names
    known values that needn't be used, such as g.
    """
    if find in known:
        raise SolveError(f"The {VARIABLES[find].name} is already given.")
    formulas = tuple(f for f in FORMULAS if _allowed(f, about))
    if "motion" in about:
        formulas = tuple(_in_motion(f) for f in formulas)
    given = frozenset(known) - optional
    for steps in range(1, MAX_STEPS + 1):
        paths = [p for p in _paths(find, known, formulas, steps) if _uses_everything(p, given)]
        if not paths:
            continue
        values = [p[-1].value.value for p in paths]
        if not all(math.isclose(v, values[0], rel_tol=1e-6, abs_tol=1e-12) for v in values):
            raise SolveError("There is more than one way to read that, with different answers.")
        return Solution(paths[0])
    raise SolveError(
        f"I couldn't find formulas that give the {VARIABLES[find].name} from exactly those values."
    )


def working(solution: Solution, known: Mapping[str, Quantity]) -> list[str]:
    """One line per step: the formula, the numbers put in, and the result."""
    values = dict(known)
    lines = []
    for step in solution.steps:
        symbol = VARIABLES[step.find].symbol
        formula = write(step.expression, lambda v: VARIABLES[v].symbol)
        numbers = write(step.expression, lambda v: show(v, values[v]))
        lines.append(f"{symbol} = {formula} = {numbers} = {show(step.find, step.value)}")
        values[step.find] = step.value
    return lines
