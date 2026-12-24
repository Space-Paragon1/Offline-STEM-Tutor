"""Question generators: unlimited practice with answers computed, not written.

A generated question's id encodes its parameters (``gen:molarity:NaCl:10:500``),
so the server can rebuild the question and its exact answer when grading,
without storing anything. The answers come from the same deterministic tools
that answer chat questions, so practice and chat always agree.
"""

from __future__ import annotations

import random
import re
from collections.abc import Sequence
from typing import Protocol

from stem_tutor.learning.models import MultipleChoice, Numeric, Question
from stem_tutor.tools.cs import ALGORITHMS, Complexity
from stem_tutor.tools.formula import mass_breakdown, molar_mass
from stem_tutor.tools.physics.formulas import VARIABLES
from stem_tutor.tools.physics.solver import solve, working
from stem_tutor.tools.physics.units import Quantity


class Generator(Protocol):
    skill: str

    def generate(self, rng: random.Random) -> Question: ...

    def rebuild(self, question_id: str) -> Question | None:
        """Recreate the question for a ``gen:`` id, or ``None`` if the id is invalid."""
        ...


def _fmt(x: float) -> str:
    return f"{x:.4g}"


# ---------------------------------------------------------------------------
# Chemistry
# ---------------------------------------------------------------------------

MOLAR_MASS_FORMULAS: tuple[str, ...] = (
    "H2O", "CO2", "NaCl", "NH3", "CH4", "HNO3", "H2SO4", "CaCO3", "KMnO4", "Ca(OH)2",
    "C6H12O6", "C2H5OH", "NaHCO3", "Fe2O3", "Mg(NO3)2", "Al2(SO4)3", "CuSO4·5H2O", "KCl",
)  # fmt: skip


class MolarMassGenerator:
    skill = "molar-mass"
    _prefix = "gen:molar-mass:"

    def generate(self, rng: random.Random) -> Question:
        return self._make(rng.choice(MOLAR_MASS_FORMULAS))

    def rebuild(self, question_id: str) -> Question | None:
        formula = question_id.removeprefix(self._prefix)
        if not question_id.startswith(self._prefix) or formula not in MOLAR_MASS_FORMULAS:
            return None
        return self._make(formula)

    def _make(self, formula: str) -> Question:
        parts = " + ".join(f"{n} × {mass / n:.3f}" for _, n, mass in mass_breakdown(formula))
        return Numeric(
            id=self._prefix + formula,
            skill=self.skill,
            prompt=f"What is the molar mass of {formula}?",
            answer=round(molar_mass(formula), 3),
            unit="g/mol",
            tolerance=0.005,
            explanation=f"Add each element's atomic mass times its count: {parts} "
            f"= {molar_mass(formula):.3f} g/mol.",
        )


MOLARITY_SOLUTES: tuple[str, ...] = ("NaCl", "KCl", "NaOH", "CaCl2", "KNO3", "MgSO4", "C6H12O6")
MOLARITY_GRAMS: tuple[int, ...] = (2, 5, 10, 20, 25, 50)
MOLARITY_ML: tuple[int, ...] = (100, 250, 500, 1000)


class MolarityGenerator:
    skill = "molarity"
    _prefix = "gen:molarity:"

    def generate(self, rng: random.Random) -> Question:
        return self._make(
            rng.choice(MOLARITY_SOLUTES), rng.choice(MOLARITY_GRAMS), rng.choice(MOLARITY_ML)
        )

    def rebuild(self, question_id: str) -> Question | None:
        m = re.fullmatch(re.escape(self._prefix) + r"([^:]+):(\d+):(\d+)", question_id)
        if m is None:
            return None
        solute, grams, ml = m.group(1), int(m.group(2)), int(m.group(3))
        if solute not in MOLARITY_SOLUTES or grams not in MOLARITY_GRAMS or ml not in MOLARITY_ML:
            return None
        return self._make(solute, grams, ml)

    def _make(self, solute: str, grams: int, ml: int) -> Question:
        mm = molar_mass(solute)
        moles = grams / mm
        litres = ml / 1000
        molarity = moles / litres
        return Numeric(
            id=f"{self._prefix}{solute}:{grams}:{ml}",
            skill=self.skill,
            prompt=f"{grams} g of {solute} is dissolved to make {ml} mL of solution. "
            "What is the molarity?",
            answer=round(molarity, 5),
            unit="mol/L",
            tolerance=0.02,
            explanation=f"Moles = {grams} g ÷ {mm:.2f} g/mol = {_fmt(moles)} mol. "
            f"Volume = {ml} mL = {litres:g} L. Molarity = {_fmt(moles)} mol ÷ {litres:g} L "
            f"= {_fmt(molarity)} mol/L.",
        )


# ---------------------------------------------------------------------------
# Computer science
# ---------------------------------------------------------------------------

COMPLEXITY_CHOICES: tuple[str, ...] = ("O(1)", "O(log n)", "O(n)", "O(n log n)", "O(n²)")
_CASES: tuple[str, ...] = ("best", "average", "worst")


def _slug(name: str) -> str:
    return re.sub(r"[^a-z0-9]+", "-", name.lower()).strip("-")


def _complexity_items() -> list[tuple[Complexity, str]]:
    """(algorithm, case) pairs whose answer is one of the standard choices."""
    return [
        (algo, case)
        for algo in ALGORITHMS
        for case in _CASES
        if getattr(algo, case) in COMPLEXITY_CHOICES
    ]


class ComplexityGenerator:
    skill = "complexity"
    _prefix = "gen:complexity:"

    def __init__(self) -> None:
        self._items = {
            f"{self._prefix}{_slug(a.name)}:{case}": (a, case) for a, case in _complexity_items()
        }

    def generate(self, rng: random.Random) -> Question:
        qid = rng.choice(sorted(self._items))
        return self._make(qid)

    def rebuild(self, question_id: str) -> Question | None:
        return self._make(question_id) if question_id in self._items else None

    def _make(self, qid: str) -> Question:
        algo, case = self._items[qid]
        correct = getattr(algo, case)
        # Options are shuffled with the id as the seed, so a rebuilt question has the
        # same order the student saw.
        rng = random.Random(qid)
        distractors = rng.sample([c for c in COMPLEXITY_CHOICES if c != correct], 3)
        options = [correct, *distractors]
        rng.shuffle(options)
        return MultipleChoice(
            id=qid,
            skill=self.skill,
            prompt=f"What is the {case}-case time complexity of {algo.name}?",
            options=options,
            answer=options.index(correct),
            explanation=f"{algo.name}: best {algo.best}, average {algo.average}, "
            f"worst {algo.worst}. {algo.note}",
        )


# ---------------------------------------------------------------------------
# Math
# ---------------------------------------------------------------------------


def _signed(n: int, unit: str = "") -> str:
    """`` + 3x`` or `` − 3x``; nothing for zero, and no 1 in front of a letter."""
    if n == 0:
        return ""
    size = "" if abs(n) == 1 and unit else str(abs(n))
    return f" {'−' if n < 0 else '+'} {size}{unit}"


def _int(n: int) -> str:
    return str(n).replace("-", "−")


class _IntegerGenerator:
    """A question set by a few whole numbers, which are also its id."""

    skill: str
    _ranges: tuple[range, ...]

    @property
    def _prefix(self) -> str:
        return f"gen:{self.skill}:"

    def _valid(self, values: Sequence[int]) -> bool:
        return True

    def generate(self, rng: random.Random) -> Question:
        while True:
            values = [rng.choice(r) for r in self._ranges]
            if self._valid(values):
                return self._make(*values)

    def rebuild(self, question_id: str) -> Question | None:
        if not question_id.startswith(self._prefix):
            return None
        parts = question_id.removeprefix(self._prefix).split(":")
        if len(parts) != len(self._ranges) or not all(re.fullmatch(r"-?\d{1,3}", p) for p in parts):
            return None
        values = [int(p) for p in parts]
        in_range = all(v in r for v, r in zip(values, self._ranges, strict=True))
        return self._make(*values) if in_range and self._valid(values) else None

    def _make(self, *values: int) -> Question:
        raise NotImplementedError

    def _question(
        self, values: Sequence[int], prompt: str, answer: int, explanation: str
    ) -> Question:
        return Numeric(
            id=self._prefix + ":".join(map(str, values)),
            skill=self.skill,
            prompt=prompt,
            answer=answer,
            unit="",
            tolerance=0.0,
            explanation=explanation,
        )


class LinearGenerator(_IntegerGenerator):
    """ax + b = c with a whole-number solution."""

    skill = "linear-equations"
    _ranges = (range(2, 10), range(-12, 13), range(-10, 11))  # a, b, x

    def _valid(self, values: Sequence[int]) -> bool:
        return values[1] != 0

    def _make(self, *values: int) -> Question:
        a, b, x = values
        c = a * x + b
        return self._question(
            values,
            f"Solve {a}x{_signed(b)} = {_int(c)}. What is x?",
            x,
            f"{'Subtract' if b > 0 else 'Add'} {abs(b)}: {a}x = {_int(a * x)}. "
            f"Divide by {a}: x = {_int(x)}.",
        )


class QuadraticGenerator(_IntegerGenerator):
    """(x − p)(x − q) = 0, asking for the larger root."""

    skill = "quadratics"
    _ranges = (range(-9, 10), range(-9, 10))  # p < q

    def _valid(self, values: Sequence[int]) -> bool:
        return values[0] < values[1] and 0 not in values

    def _make(self, *values: int) -> Question:
        p, q = values
        return self._question(
            values,
            f"Solve x²{_signed(-(p + q), 'x')}{_signed(p * q)} = 0. What is the larger solution?",
            q,
            f"Factor: (x{_signed(-p)})(x{_signed(-q)}) = 0, so x = {_int(p)} or x = {_int(q)}.",
        )


class DerivativeGenerator(_IntegerGenerator):
    """The slope of ax³ + bx² + cx at a point."""

    skill = "derivatives"
    _ranges = (range(1, 5), range(-6, 7), range(-9, 10), range(-3, 4))  # a, b, c, point

    def _make(self, *values: int) -> Question:
        a, b, c, x = values
        lead = "x³" if a == 1 else f"{a}x³"
        slope = 3 * a * x * x + 2 * b * x + c
        return self._question(
            values,
            f"f(x) = {lead}{_signed(b, 'x²')}{_signed(c, 'x')}. What is f′({_int(x)})?",
            slope,
            f"f′(x) = {3 * a}x²{_signed(2 * b, 'x')}{_signed(c)}, "
            f"so f′({_int(x)}) = {_int(slope)}.",
        )


class IntegralGenerator(_IntegerGenerator):
    """A definite integral of 3ax² + 2bx + c from 0, with a whole-number value."""

    skill = "integrals"
    _ranges = (range(1, 4), range(-4, 5), range(-6, 7), range(1, 4))  # a, b, c, upper

    def _make(self, *values: int) -> Question:
        a, b, c, upper = values
        area = a * upper**3 + b * upper**2 + c * upper
        lead = "x³" if a == 1 else f"{a}x³"
        return self._question(
            values,
            f"What is the integral of {3 * a}x²{_signed(2 * b, 'x')}{_signed(c)} "
            f"from 0 to {upper}?",
            area,
            f"An antiderivative is F(x) = {lead}{_signed(b, 'x²')}{_signed(c, 'x')}. "
            f"F({upper}) − F(0) = {_int(area)}.",
        )


# ---------------------------------------------------------------------------
# Physics
# ---------------------------------------------------------------------------


class _PhysicsGenerator(_IntegerGenerator):
    """A word problem whose answer and working come from the physics solver."""

    _unit: str

    def _text(self, *values: int) -> str:
        raise NotImplementedError

    def _known(self, *values: int) -> dict[str, float]:
        """What is given, in SI units."""
        raise NotImplementedError

    _find: str
    _about: frozenset[str] = frozenset()

    def _make(self, *values: int) -> Question:
        known = {
            name: Quantity(value, VARIABLES[name].dims)
            for name, value in self._known(*values).items()
        }
        solution = solve(self._find, known, self._about)
        return Numeric(
            id=self._prefix + ":".join(map(str, values)),
            skill=self.skill,
            prompt=self._text(*values),
            answer=float(f"{solution.value.value:.6g}"),
            unit=VARIABLES[self._find].unit,
            tolerance=0.02,
            explanation=". ".join(working(solution, known)) + ".",
        )


class MotionGenerator(_PhysicsGenerator):
    """How far something goes while it speeds up steadily."""

    skill = "motion"
    _ranges = (range(0, 21, 2), range(1, 7), range(2, 11))  # u, a, t
    _find = "distance"
    _about = frozenset({"motion"})

    def _known(self, *values: int) -> dict[str, float]:
        u, a, t = values
        return {"initial_speed": u, "acceleration": a, "time": t}

    def _text(self, *values: int) -> str:
        u, a, t = values
        start = f"moving at {u} m/s" if u else "at rest"
        return f"A car {start} accelerates at {a} m/s² for {t} s. How far does it travel?"


class ForceGenerator(_PhysicsGenerator):
    """The force behind a change of speed: the acceleration first, then F = ma."""

    skill = "forces"
    _ranges = (range(2, 21), range(0, 11, 2), range(12, 33, 4), range(4, 13))  # m×100, u, v, t
    _find = "force"
    _about = frozenset({"motion"})

    def _known(self, *values: int) -> dict[str, float]:
        m, u, v, t = values
        return {"mass": 100 * m, "initial_speed": u, "final_speed": v, "time": t}

    def _text(self, *values: int) -> str:
        m, u, v, t = values
        start = f"{u} m/s" if u else "rest"
        return (
            f"A {100 * m} kg car accelerates from {start} to {v} m/s in {t} s. "
            "What resultant force acts on it?"
        )


class KineticEnergyGenerator(_PhysicsGenerator):
    skill = "energy"
    _ranges = (range(1, 31), range(2, 21))  # m, v
    _find = "kinetic_energy"

    def _known(self, *values: int) -> dict[str, float]:
        return {"mass": values[0], "speed": values[1]}

    def _text(self, *values: int) -> str:
        return f"What is the kinetic energy of a {values[0]} kg object moving at {values[1]} m/s?"


class CircuitGenerator(_PhysicsGenerator):
    skill = "circuits"
    _ranges = (range(3, 25, 3), range(2, 61, 2))  # V, R
    _find = "current"

    def _known(self, *values: int) -> dict[str, float]:
        return {"voltage": values[0], "resistance": values[1]}

    def _text(self, *values: int) -> str:
        return (
            f"A {values[1]} Ω resistor is connected to a {values[0]} V battery. "
            "What current flows through it?"
        )


class WaveGenerator(_PhysicsGenerator):
    skill = "waves"
    _ranges = (range(2, 101, 2), range(1, 21))  # f, λ
    _find = "speed"

    def _known(self, *values: int) -> dict[str, float]:
        return {"frequency": values[0], "wavelength": values[1]}

    def _text(self, *values: int) -> str:
        return (
            f"A wave has a frequency of {values[0]} Hz and a wavelength of {values[1]} m. "
            "What is its speed?"
        )


def default_generators() -> Sequence[Generator]:
    return (
        MolarMassGenerator(),
        MolarityGenerator(),
        ComplexityGenerator(),
        LinearGenerator(),
        QuadraticGenerator(),
        DerivativeGenerator(),
        IntegralGenerator(),
        MotionGenerator(),
        ForceGenerator(),
        KineticEnergyGenerator(),
        CircuitGenerator(),
        WaveGenerator(),
    )
