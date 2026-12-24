"""The physics tools: typed arguments, and reading them out of a question."""

from __future__ import annotations

import re
from typing import Annotated, Literal

from pydantic import AfterValidator, BaseModel, Field, model_validator

from stem_tutor.core.types import Subject
from stem_tutor.tools.base import ToolResult
from stem_tutor.tools.physics.formulas import VARIABLES
from stem_tutor.tools.physics.reading import (
    GRAVITY,
    NotUnderstood,
    Problem,
    find_quantities,
    read_problem,
)
from stem_tutor.tools.physics.solver import Solution, number, show, solve, working
from stem_tutor.tools.physics.units import (
    RESISTANCE,
    SPEED,
    TEMPERATURE,
    TIME,
    VOLTAGE,
    Quantity,
    Unit,
    UnitError,
    parse_unit,
    read_unit,
    tidy,
)

MAX_QUESTION = 800
_PHYSICS = frozenset({Subject.PHYSICS})


def _numbered(lines: list[str]) -> str:
    return "\n".join(f"{i}. {line}" for i, line in enumerate(lines, start=1))


# ---------------------------------------------------------------------------
# Word problems
# ---------------------------------------------------------------------------


def _known_variable(name: str) -> str:
    if name not in VARIABLES:
        raise ValueError(f"unknown quantity {name!r}; use one of {', '.join(VARIABLES)}")
    return name


VariableName = Annotated[
    str, AfterValidator(_known_variable), Field(json_schema_extra={"enum": list(VARIABLES)})
]


class KnownValue(BaseModel):
    quantity: VariableName
    value: float
    unit: str = Field(min_length=1, max_length=40, description="As written, e.g. 'km/h'.")


class PhysicsArgs(BaseModel):
    find: VariableName = Field(description="The quantity to calculate.")
    known: list[KnownValue] = Field(min_length=1, max_length=8)
    starts_from_rest: bool = False
    comes_to_rest: bool = False


def _problem(args: PhysicsArgs) -> Problem:
    from stem_tutor.tools.physics.reading import Given

    given: dict[str, Given] = {}

    def put(name: str, value: Quantity, text: str = "") -> None:
        if name in given:
            raise ValueError(f"{VARIABLES[name].name} is given twice")
        given[name] = Given(name, value, text)

    for item in args.known:
        variable, unit = VARIABLES[item.quantity], parse_unit(item.unit)
        if unit.dims != variable.dims:
            raise ValueError(
                f"{variable.name} can't be measured in {item.unit}; its unit is {variable.unit}"
            )
        change = item.quantity == "temperature_change"
        value = unit.difference(item.value) if change else unit.quantity(item.value)
        put(item.quantity, value, f"{number(item.value)} {unit.text}")
    if args.starts_from_rest:
        put("initial_speed", Quantity(0.0, SPEED))
    if args.comes_to_rest:
        put("final_speed", Quantity(0.0, SPEED))
    names = {args.find, *given}
    about, optional, notes = set(), set(), []
    about.add("motion" if names & {"initial_speed", "final_speed"} else "steady")
    for name, topic in (("moment", "turning"), ("radius", "circle"), ("charge", "charge")):
        if name in names:
            about.add(topic)
    if names & {"weight", "potential_energy", "depth"} and "gravity" not in names:
        put("gravity", Quantity(GRAVITY, VARIABLES["gravity"].dims))
        optional.add("gravity")
        notes.append(f"I used g = {GRAVITY} m/s².")
    return Problem(args.find, list(given.values()), frozenset(about), frozenset(optional), notes)


def _friendly(name: str, value: Quantity) -> str:
    """Long times also in minutes, hours or days."""
    if VARIABLES[name].dims == TIME and value.value >= 120:
        for size, unit in ((86400, "days"), (3600, "hours"), (60, "minutes")):
            if value.value >= 2 * size:
                return f" (about {value.value / size:.3g} {unit})"
    return ""


def _answer(problem: Problem, solution: Solution) -> ToolResult:
    find, value = problem.find, solution.value
    variable = VARIABLES[find]
    amount, unit = value.value, variable.unit
    if problem.unit and problem.unit.dims == value.dims:
        change = find == "temperature_change"
        amount = value.value / problem.unit.factor if change else problem.unit.of(value)
        unit = problem.unit.text
    headline = f"{variable.name[0].upper()}{variable.name[1:]}: {variable.symbol} = "
    headline += f"**{number(amount)} {unit}**"
    if unit == variable.unit:
        headline += _friendly(find, value)

    known = []
    for g in problem.given:
        v = VARIABLES[g.variable]
        in_si = show(g.variable, g.value)
        written = tidy(g.text).replace("-", "−") if g.text else in_si
        same = re.sub(r"[\s·]", "", written) == re.sub(r"[\s·]", "", in_si)
        plain = re.fullmatch(r"[−\d.,\s]+\S+(?:\s\S+)?", written) and not same
        known.append(f"{v.symbol} = {written} = {in_si}" if plain else f"{v.symbol} = {in_si}")
    lines = ["Known: " + ", ".join(known)]
    lines += working(solution, problem.known)
    if unit != variable.unit:
        lines.append(f"{variable.symbol} = {show(find, value)} = {number(amount)} {unit}")
    notes = list(problem.notes)
    if find in ("acceleration", "force") and value.value < 0 and not any(
        "negative" in n for n in notes
    ):  # fmt: skip
        notes.append("The minus sign means it points against the motion, so it slows down.")
    used = {s for step in solution.steps for s in (step.find,)} | set(problem.known)
    if "mass" in problem.optional and "mass" in used and not any(
        "mass" in step.expression for step in solution.steps
    ):  # fmt: skip
        notes.append("The mass doesn't matter here: without air, everything falls equally fast.")
    body = f"{headline}\n\n{_numbered(lines)}"
    if notes:
        body += "\n\n" + " ".join(notes)
    return ToolResult(body, {"quantity": find, "value": float(f"{amount:.12g}"), "unit": unit})


class PhysicsTool:
    name = "physics"
    description = (
        "Solves physics problems with units: motion, falling, forces, weight, momentum, work, "
        "energy, power, springs, density, pressure, heat, waves and simple circuits. Combines "
        "up to three formulas and shows the working. Not for friction, angles or collisions."
    )
    subjects = _PHYSICS
    args_model = PhysicsArgs

    def _solve(self, question: str) -> ToolResult:
        if len(question) > MAX_QUESTION:
            raise NotUnderstood
        problem = read_problem(question)
        solution = solve(problem.find, problem.known, problem.about, problem.optional)
        return _answer(problem, solution)

    def matches(self, question: str) -> bool:
        try:
            self._solve(question)
        except ValueError:
            return False
        return True

    def run(self, question: str) -> ToolResult:
        try:
            return self._solve(question)
        except NotUnderstood:
            raise ValueError(
                "I couldn't read that as a physics problem I can solve exactly. Give each value "
                "with its unit and one thing to find, e.g. `A 5 kg box accelerates at 2 m/s². "
                "What is the force?`"
            ) from None

    def invoke(self, args: PhysicsArgs) -> ToolResult:
        problem = _problem(args)
        return _answer(problem, solve(problem.find, problem.known, problem.about, problem.optional))


# ---------------------------------------------------------------------------
# Unit conversion
# ---------------------------------------------------------------------------


class ConvertArgs(BaseModel):
    value: float
    from_unit: str = Field(min_length=1, max_length=40, description="e.g. 'km/h'")
    to_unit: str = Field(min_length=1, max_length=40, description="e.g. 'm/s'")


def _convert(value: float, start: Unit, end: Unit) -> ToolResult:
    if start.dims != end.dims:
        raise UnitError(
            f"{start.text} and {end.text} measure different things, so one can't be converted "
            "to the other."
        )
    quantity = start.quantity(value)
    if start.dims == TEMPERATURE and quantity.value < -1e-9:
        raise UnitError("That is below absolute zero (0 K, or −273.15 °C).")
    result = end.of(quantity)
    left, right = f"{number(value)} {start.text}", f"{number(result)} {end.text}"
    if start.offset or end.offset:
        steps = []
        kelvin = number(round(quantity.value, 6))
        if start.text != "K":
            how = "+ 273.15" if start.text == "°C" else "− 32) × 5/9 + 273.15"
            first = number(value) if start.text == "°C" else f"({number(value)}"
            steps.append(f"In kelvin: {first} {how} = {kelvin} K")
        if end.text != "K":
            how = "− 273.15" if end.text == "°C" else "− 273.15) × 9/5 + 32"
            first = kelvin if end.text == "°C" else f"({kelvin}"
            steps.append(f"In {end.text}: {first} {how} = {right}")
    else:
        factor = start.factor / end.factor
        steps = [f"1 {start.text} = {number(factor)} {end.text}"]
        if factor < 1:
            steps[0] += f", because 1 {end.text} = {number(1 / factor)} {start.text}"
        steps.append(f"{number(value)} × {number(factor)} = {number(result)}")
    data = {"value": result, "unit": end.text}
    return ToolResult(f"{left} = **{right}**\n\n{_numbered(steps)}", data)


class ConvertUnitsTool:
    name = "convert_units"
    description = (
        "Converts a value to another unit, e.g. 72 km/h to m/s, 25 °C to K or 3 kWh to J, "
        "including compound units and SI prefixes."
    )
    subjects = frozenset({Subject.PHYSICS, Subject.CHEM})
    main_subject = Subject.PHYSICS
    args_model = ConvertArgs

    # "Convert 72 km/h to m/s", "72 km/h in m/s", "What is 5 miles in km?"
    _lead = re.compile(
        r"^\W*(?:please\s+)?(?:convert|change|express|write|what(?:'s|\s+is)|how\s+much\s+is)?\s*$",
        re.I,
    )
    _to = re.compile(r"\s*(?:=|(?:in)?to|in|as|equals?|is\s+how\s+many)\s+(?:the\s+unit\s+)?", re.I)
    # "How many joules are in 3 kWh?"
    _how_many = re.compile(r"\bhow\s+many\s+", re.I)
    _temperatures = re.compile(
        r"\d\s*[CFK]\b.*\b(?:to|in|into)\s+(?:kelvin|celsius|fahrenheit|[CFK])$", re.I
    )
    _bare_temperature = re.compile(r"(?<=\d)\s*([CF])\b")

    def _parse(self, question: str) -> tuple[float, Unit, Unit] | None:
        text = re.sub(r"\s+", " ", tidy(question)).strip().rstrip("?. ")
        if len(text) > 120:
            return None
        if self._temperatures.search(text):
            text = self._bare_temperature.sub(r" °\1", text)
            text = re.sub(r"\b([CF])$", r"°\1", text)
        items, bare = find_quantities(text)
        if len(items) != 1 or bare:
            return None
        item = items[0]
        many = self._how_many.match(text)
        if many:
            target = read_unit(text, many.end())
            if target is None:
                return None
            between = text[target[1] : item.start]
            if not re.fullmatch(r" (?:are |is )?(?:there )?(?:in |equal to |= ?)?", between):
                return None
            return (item.value, item.unit, target[0]) if item.end == len(text) else None
        to = self._to.match(text, item.end)
        if to is None or not self._lead.match(text[: item.start]):
            return None
        target = read_unit(text, to.end())
        if target is None or target[1] != len(text):
            return None
        return item.value, item.unit, target[0]

    def matches(self, question: str) -> bool:
        found = self._parse(question)
        return found is not None and found[1].dims == found[2].dims

    def run(self, question: str) -> ToolResult:
        found = self._parse(question)
        if found is None:
            raise ValueError("Tell me a value and two units, e.g. `convert 72 km/h to m/s`.")
        return _convert(*found)

    def invoke(self, args: ConvertArgs) -> ToolResult:
        return _convert(args.value, parse_unit(args.from_unit), parse_unit(args.to_unit))


# ---------------------------------------------------------------------------
# Resistors
# ---------------------------------------------------------------------------


class ResistorArgs(BaseModel):
    resistances: list[float] = Field(min_length=2, max_length=10, description="In ohms.")
    arrangement: Literal["series", "parallel"]
    voltage: float | None = Field(None, description="Of the supply in volts, for the current.")

    @model_validator(mode="after")
    def _positive(self) -> ResistorArgs:
        if any(r <= 0 for r in self.resistances):
            raise ValueError("every resistance must be more than 0 Ω")
        return self


class ResistorTool:
    name = "combine_resistors"
    description = (
        "Finds the total resistance of resistors in series or in parallel, and the total "
        "current if the supply voltage is given."
    )
    subjects = _PHYSICS
    args_model = ResistorArgs

    _part = re.compile(
        r"\b(?:each|every|one\s+of|identical)\b|\b(?:across|through|in)\s+the\s+(?:\d|first|second|"
        r"smaller|larger)|\bpower\b|\bcharge\b|\benergy\b", re.I
    )  # fmt: skip

    def _parse(self, question: str) -> ResistorArgs | None:
        text = tidy(question)
        series = re.search(r"\bseries\b", text, re.I) is not None
        parallel = re.search(r"\bparallel\b", text, re.I) is not None
        items, bare = find_quantities(re.sub(r"(\d),? and (\d)", r"\1 Ω and \2", text))
        ohms = [i for i in items if i.unit.dims == RESISTANCE]
        volts = [i for i in items if i.unit.dims == VOLTAGE]
        if series == parallel or bare or len(ohms) < 2 or len(volts) > 1:
            return None
        if len(ohms) + len(volts) != len(items) or self._part.search(text):
            return None
        current = re.search(r"\bcurrent\b", text, re.I) is not None
        if current != bool(volts) or not (current or re.search(r"\bresistance\b", text, re.I)):
            return None
        return ResistorArgs(
            resistances=[i.quantity.value for i in ohms],
            arrangement="series" if series else "parallel",
            voltage=volts[0].quantity.value if volts else None,
        )

    def matches(self, question: str) -> bool:
        try:
            return self._parse(question) is not None
        except ValueError:
            return False

    def run(self, question: str) -> ToolResult:
        args = self._parse(question)
        if args is None:
            raise ValueError(
                "Give at least two resistances and say if they are in series or in parallel, "
                "e.g. `total resistance of 4 ohm and 6 ohm in parallel`."
            )
        return self.invoke(args)

    def invoke(self, args: ResistorArgs) -> ToolResult:
        parts = [number(r) for r in args.resistances]
        if args.arrangement == "series":
            total = sum(args.resistances)
            steps = [
                "In series the current passes through each one, so the resistances add up.",
                f"R = {' + '.join(parts)} = {number(total)} Ω",
            ]
        else:
            total = 1 / sum(1 / r for r in args.resistances)
            steps = [
                "In parallel the current has several paths, so the reciprocals add up.",
                f"1/R = {' + '.join(f'1/{p}' for p in parts)} = {number(1 / total)} 1/Ω",
                f"R = 1 / {number(1 / total)} = {number(total)} Ω, less than the smallest one",
            ]
        headline, data = f"R = **{number(total)} Ω**", {"resistance": total}
        if args.voltage is not None:
            current = args.voltage / total
            steps.append(f"I = V / R = {number(args.voltage)} V / {number(total)} Ω")
            headline = f"I = **{number(current)} A** (total resistance {number(total)} Ω)"
            data["current"] = current
        return ToolResult(f"{headline}\n\n{_numbered(steps)}", data)


def physics_tools() -> list[ConvertUnitsTool | ResistorTool | PhysicsTool]:
    return [ConvertUnitsTool(), ResistorTool(), PhysicsTool()]
