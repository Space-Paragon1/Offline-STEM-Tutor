"""The formulas, and how each one is rearranged, evaluated and written out.

Each rearrangement is written once, as a small expression such as ``sqrt(v**2 - u**2)``.
The same expression gives the number, the unit and the working the student sees, so the
three can't disagree.
"""

from __future__ import annotations

import ast
from collections.abc import Callable, Mapping
from dataclasses import dataclass
from functools import lru_cache

from stem_tutor.tools.physics.units import (
    ACCELERATION,
    AREA,
    CAPACITANCE,
    CHARGE,
    CURRENT,
    ENERGY,
    FORCE,
    FREQUENCY,
    LENGTH,
    MASS,
    POWER,
    PRESSURE,
    RESISTANCE,
    SPEED,
    TEMPERATURE,
    TIME,
    VOLTAGE,
    VOLUME,
    Dimensions,
    Quantity,
    dims,
)


@dataclass(frozen=True)
class Variable:
    """Something a formula relates, such as the final speed."""

    symbol: str
    name: str
    unit: str  # the SI unit answers are given in
    dims: Dimensions


VARIABLES: dict[str, Variable] = {
    "distance": Variable("s", "distance", "m", LENGTH),
    "height": Variable("h", "height", "m", LENGTH),
    "depth": Variable("h", "depth", "m", LENGTH),
    "radius": Variable("r", "radius", "m", LENGTH),
    "extension": Variable("x", "extension", "m", LENGTH),
    "wavelength": Variable("λ", "wavelength", "m", LENGTH),
    "time": Variable("t", "time", "s", TIME),
    "period": Variable("T", "period", "s", TIME),
    "speed": Variable("v", "speed", "m/s", SPEED),
    "initial_speed": Variable("u", "initial speed", "m/s", SPEED),
    "final_speed": Variable("v", "final speed", "m/s", SPEED),
    "acceleration": Variable("a", "acceleration", "m/s²", ACCELERATION),
    "gravity": Variable("g", "gravitational field strength", "m/s²", ACCELERATION),
    "mass": Variable("m", "mass", "kg", MASS),
    "force": Variable("F", "force", "N", FORCE),
    "weight": Variable("W", "weight", "N", FORCE),
    "momentum": Variable("p", "momentum", "kg·m/s", dims(1, 1, -1)),
    "impulse": Variable("J", "impulse", "N·s", dims(1, 1, -1)),
    "work": Variable("W", "work", "J", ENERGY),
    "energy": Variable("E", "energy", "J", ENERGY),
    "kinetic_energy": Variable("Eₖ", "kinetic energy", "J", ENERGY),
    "potential_energy": Variable("Eₚ", "potential energy", "J", ENERGY),
    "elastic_energy": Variable("Eₑ", "elastic energy", "J", ENERGY),
    "heat": Variable("Q", "heat", "J", ENERGY),
    "moment": Variable("M", "moment", "N·m", ENERGY),
    "power": Variable("P", "power", "W", POWER),
    "spring_constant": Variable("k", "spring constant", "N/m", dims(0, 1, -2)),
    "density": Variable("ρ", "density", "kg/m³", dims(-3, 1)),
    "volume": Variable("V", "volume", "m³", VOLUME),
    "area": Variable("A", "area", "m²", AREA),
    "pressure": Variable("p", "pressure", "Pa", PRESSURE),
    "frequency": Variable("f", "frequency", "Hz", FREQUENCY),
    "voltage": Variable("V", "voltage", "V", VOLTAGE),
    "current": Variable("I", "current", "A", CURRENT),
    "resistance": Variable("R", "resistance", "Ω", RESISTANCE),
    "charge": Variable("Q", "charge", "C", CHARGE),
    "capacitance": Variable("C", "capacitance", "F", CAPACITANCE),
    "specific_heat": Variable("c", "specific heat capacity", "J/(kg·K)", dims(2, 0, -2, 0, -1)),
    "temperature_change": Variable("ΔT", "temperature change", "K", TEMPERATURE),
}


# ---------------------------------------------------------------------------
# Expressions
# ---------------------------------------------------------------------------

_FRACTIONS = {0.5: "½"}
_POWERS = {2: "²", 3: "³"}


@lru_cache(maxsize=512)
def _parse(expression: str) -> ast.expr:
    return ast.parse(expression, mode="eval").body


def variables_in(expression: str) -> frozenset[str]:
    nodes = ast.walk(_parse(expression))
    return frozenset(n.id for n in nodes if isinstance(n, ast.Name) and n.id != "sqrt")


def evaluate(expression: str, values: Mapping[str, Quantity]) -> Quantity:
    """The expression's value and unit. Only what the formulas below use is supported."""

    def walk(node: ast.expr) -> Quantity:
        if isinstance(node, ast.Name):
            return values[node.id]
        if isinstance(node, ast.Constant):
            return Quantity(float(node.value))  # type: ignore[arg-type]
        if isinstance(node, ast.UnaryOp):
            return -walk(node.operand)
        if isinstance(node, ast.Call):
            return walk(node.args[0]).sqrt()
        assert isinstance(node, ast.BinOp)
        left = walk(node.left)
        if isinstance(node.op, ast.Pow):
            assert isinstance(node.right, ast.Constant)
            return left.power(int(node.right.value))  # type: ignore[arg-type]
        right = walk(node.right)
        if isinstance(node.op, ast.Add):
            return left + right
        if isinstance(node.op, ast.Sub):
            return left - right
        return left * right if isinstance(node.op, ast.Mult) else left / right

    return walk(_parse(expression))


def write(expression: str, show: Callable[[str], str]) -> str:
    """The expression as a student would write it. ``show`` gives each variable's text:
    its symbol, or its value."""

    def walk(node: ast.expr, level: int) -> str:
        """``level`` 0: anything goes, 1: brackets around sums, 2: also around products."""
        if isinstance(node, ast.Name):
            text = show(node.id)
            wrap = " " in text and (level == 2 or (level == 1 and "×" in text))
            return f"({text})" if wrap else text
        if isinstance(node, ast.Constant):
            value = float(node.value)  # type: ignore[arg-type]
            return _FRACTIONS.get(value, f"{value:g}")
        if isinstance(node, ast.UnaryOp):
            text = "−" + walk(node.operand, 2)
            return f"({text})" if level else text
        if isinstance(node, ast.Call):
            return f"√({walk(node.args[0], 0)})"
        assert isinstance(node, ast.BinOp)
        if isinstance(node.op, ast.Pow):
            assert isinstance(node.right, ast.Constant)
            return walk(node.left, 2) + _POWERS[int(node.right.value)]  # type: ignore[arg-type]
        if isinstance(node.op, (ast.Add, ast.Sub)):
            sign = "+" if isinstance(node.op, ast.Add) else "−"
            text = f"{walk(node.left, 0)} {sign} {walk(node.right, 1)}"
            return f"({text})" if level else text
        if isinstance(node.op, ast.Mult):
            text = f"{walk(node.left, 1)} × {walk(node.right, 1)}"
        else:
            simple = isinstance(node.right, (ast.Name, ast.Constant))
            below = walk(node.right, 1 if simple else 2)
            text = f"{walk(node.left, 1)} / {below}"
        return f"({text})" if level == 2 else text

    return walk(_parse(expression), 0)


# ---------------------------------------------------------------------------
# Formulas
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class Formula:
    """A relation and its rearrangement for each variable that can be the unknown."""

    solved: Mapping[str, str]  # variable -> expression
    needs: str = ""  # only used when the question is about this, such as "motion"

    @property
    def variables(self) -> frozenset[str]:
        return frozenset(self.solved)


def _product(whole: str, *parts: str, constant: str = "", needs: str = "") -> Formula:
    """whole = constant × part × part…, rearranged for each of them."""
    k = f"{constant}*" if constant else ""
    solved = {whole: k + "*".join(parts)}
    for part in parts:
        others = [p for p in parts if p != part]
        below = k + "*".join(others)
        many = bool(constant) or len(others) > 1
        solved[part] = f"{whole} / ({below})" if many else f"{whole} / {below}"
    return Formula(solved, needs)


FORMULAS: tuple[Formula, ...] = (
    # Motion
    _product("distance", "speed", "time", needs="steady"),
    Formula(
        {
            "final_speed": "initial_speed + acceleration*time",
            "initial_speed": "final_speed - acceleration*time",
            "acceleration": "(final_speed - initial_speed) / time",
            "time": "(final_speed - initial_speed) / acceleration",
        },
        "motion",
    ),
    Formula(
        {
            "distance": "initial_speed*time + 0.5*acceleration*time**2",
            "initial_speed": "(distance - 0.5*acceleration*time**2) / time",
            "acceleration": "2*(distance - initial_speed*time) / time**2",
            "time": "(sqrt(initial_speed**2 + 2*acceleration*distance) - initial_speed)"
            " / acceleration",
        },
        "motion",
    ),
    Formula(
        {
            "final_speed": "sqrt(initial_speed**2 + 2*acceleration*distance)",
            "initial_speed": "sqrt(final_speed**2 - 2*acceleration*distance)",
            "acceleration": "(final_speed**2 - initial_speed**2) / (2*distance)",
            "distance": "(final_speed**2 - initial_speed**2) / (2*acceleration)",
        },
        "motion",
    ),
    Formula(
        {
            "distance": "0.5*(initial_speed + final_speed)*time",
            "time": "2*distance / (initial_speed + final_speed)",
            "initial_speed": "2*distance / time - final_speed",
            "final_speed": "2*distance / time - initial_speed",
        },
        "motion",
    ),
    # Forces
    _product("force", "mass", "acceleration"),
    _product("weight", "mass", "gravity"),
    _product("momentum", "mass", "speed"),
    _product("impulse", "force", "time"),
    Formula(
        {
            "impulse": "mass*(final_speed - initial_speed)",
            "mass": "impulse / (final_speed - initial_speed)",
            "final_speed": "initial_speed + impulse / mass",
            "initial_speed": "final_speed - impulse / mass",
        },
        "motion",
    ),
    _product("force", "spring_constant", "extension"),
    _product("moment", "force", "distance", needs="turning"),
    Formula(
        {
            "acceleration": "speed**2 / radius",
            "speed": "sqrt(acceleration*radius)",
            "radius": "speed**2 / acceleration",
        },
        "circle",
    ),
    # Energy
    _product("work", "force", "distance"),
    Formula(
        {
            "kinetic_energy": "0.5*mass*speed**2",
            "mass": "2*kinetic_energy / speed**2",
            "speed": "sqrt(2*kinetic_energy / mass)",
        }
    ),
    _product("potential_energy", "mass", "gravity", "height"),
    Formula(
        {
            "elastic_energy": "0.5*spring_constant*extension**2",
            "spring_constant": "2*elastic_energy / extension**2",
            "extension": "sqrt(2*elastic_energy / spring_constant)",
        }
    ),
    _product("work", "power", "time"),
    _product("energy", "power", "time"),
    _product("heat", "power", "time"),
    _product("potential_energy", "power", "time"),
    _product("power", "force", "speed"),
    _product("heat", "mass", "specific_heat", "temperature_change"),
    # Matter
    _product("mass", "density", "volume"),
    _product("force", "pressure", "area"),
    _product("pressure", "density", "gravity", "depth"),
    # Waves
    _product("speed", "frequency", "wavelength"),
    Formula({"period": "1 / frequency", "frequency": "1 / period"}),
    # Electricity
    _product("voltage", "current", "resistance"),
    _product("power", "current", "voltage"),
    Formula(
        {
            "power": "current**2*resistance",
            "current": "sqrt(power / resistance)",
            "resistance": "power / current**2",
        }
    ),
    Formula(
        {
            "power": "voltage**2 / resistance",
            "voltage": "sqrt(power*resistance)",
            "resistance": "voltage**2 / power",
        }
    ),
    _product("charge", "current", "time"),
    _product("charge", "capacitance", "voltage"),
    _product("energy", "charge", "voltage", needs="charge"),
    Formula(
        {
            "energy": "0.5*capacitance*voltage**2",
            "capacitance": "2*energy / voltage**2",
            "voltage": "sqrt(2*energy / capacitance)",
        }
    ),
)
