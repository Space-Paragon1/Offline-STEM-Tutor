# ruff: noqa: E501  (whole questions read better on one line)
"""Physics: units, formulas, word problems, unit conversion and resistor networks.

The solver answers without a model, so a misread question would be a wrong answer stated
with confidence. ``DECLINED`` matters as much as ``SOLVED``: when in doubt, it must not answer.
"""

from __future__ import annotations

import math
import random

import pytest

from stem_tutor.core.tool_calling import ToolCaller
from stem_tutor.core.types import Subject
from stem_tutor.learning.bank import BUILTIN_PACKS_DIR, QuestionBank
from stem_tutor.learning.grading import grade
from stem_tutor.learning.models import Numeric
from stem_tutor.llm.fake import FakeProvider
from stem_tutor.tools.base import ToolError, ToolInputError, ToolRegistry, default_registry
from stem_tutor.tools.physics.formulas import FORMULAS, VARIABLES, Formula, evaluate, variables_in
from stem_tutor.tools.physics.solver import SolveError, number, solve
from stem_tutor.tools.physics.tools import physics_tools
from stem_tutor.tools.physics.units import NONE, Quantity, UnitError, parse_unit, read_unit
from stem_tutor.tools.testing import assert_valid_tool

SOLVED: list[tuple[str, float]] = [
    ("A 5 kg box accelerates at 2 m/s². What is the force?", 10),
    ("What force is needed to give a 1,200 kg car an acceleration of 3 m/s^2?", 3600),
    ("A car accelerates from rest to 20 m/s in 10 s. What is its acceleration?", 2),
    ("A 1000 kg car accelerates from rest to 72 km/h in 10 s. What force is needed?", 2000),
    ("A car travelling at 30 m/s brakes and comes to rest in 6 s. How far does it travel?", 90),
    ("A car travelling at 30 m/s brakes to a stop in 6 s. What is the deceleration?", -5),
    (
        "A car moving at 20 m/s is stopped by a braking force of 5000 N. Its mass is 1000 kg. How far does it go?",
        40,
    ),
    ("A ball is dropped from a height of 20 m. How long does it take to hit the ground?", 2.019),
    ("How fast is a stone going after falling for 3 s?", 29.43),
    ("A 2 kg ball is dropped from 10 m. How fast does it hit the ground?", 14.01),
    (
        "A 2 kg ball is dropped from a height of 10 m. What is its kinetic energy when it hits the ground?",
        196.2,
    ),
    ("A ball is thrown vertically upwards at 15 m/s. How high does it go?", 11.47),
    (
        "A ball is thrown straight up at 20 m/s. How long does it take to reach its maximum height?",
        2.039,
    ),
    ("A ball is thrown upward at 20 m/s. What is its height after 1 s?", 15.095),
    ("A car travels 150 km in 2.5 hours. What is its average speed in km/h?", 60),
    ("How long does it take to travel 100 km at 80 km/h?", 4500),
    ("How far does a train go in 30 minutes at 120 km/h?", 60000),
    ("What is the kinetic energy of a 1500 kg car moving at 20 m/s?", 300000),
    ("What is the potential energy of a 2 kg book on a shelf 3 m high?", 58.86),
    ("How much work is done lifting a 10 kg box 2 m?", 196.2),
    ("How much work is done by a force of 50 N over a distance of 4 m?", 200),
    ("A motor lifts a 50 kg load by 10 m in 5 s. What is its power?", 981),
    ("What is the weight of a 70 kg person?", 686.7),
    ("What is the mass of an object that weighs 98.1 N?", 10),
    ("An object weighs 16 N on the Moon, where g = 1.6 m/s². What is its mass?", 10),
    ("What is the momentum of a 0.15 kg ball moving at 40 m/s?", 6),
    ("A force of 200 N acts for 0.05 s. What is the impulse?", 10),
    ("A spring stretches 0.1 m when a force of 20 N is applied. What is the spring constant?", 200),
    (
        "How far does a spring with a spring constant of 250 N/m stretch under a force of 10 N?",
        0.04,
    ),
    ("What energy is stored in a spring with spring constant 200 N/m compressed by 5 cm?", 0.25),
    ("What is the density of a 2 kg block with a volume of 0.001 m³?", 2000),
    ("What is the mass of 500 cm³ of a metal with density 7.8 g/cm³?", 3.9),
    ("A force of 100 N acts on an area of 0.5 m². What is the pressure?", 200),
    ("What is the pressure at a depth of 10 m in water?", 98100),
    ("What is the wavelength of a 100 MHz radio wave?", 2.998),
    ("A wave has a frequency of 50 Hz and a wavelength of 4 m. What is its speed?", 200),
    ("Sound travels at 340 m/s. What is the wavelength of a 170 Hz note?", 2),
    ("What is the period of a wave with frequency 50 Hz?", 0.02),
    ("What current flows through a 10 ohm resistor connected to a 12 V battery?", 1.2),
    ("What is the resistance if a 230 V supply drives 4.6 A?", 50),
    ("What is the power of a heater that draws 10 A from a 230 V supply?", 2300),
    ("A 60 W bulb is left on for 2 hours. How much energy does it use in kWh?", 0.12),
    ("What current does a 60 W bulb draw at 240 V?", 0.25),
    ("How much charge flows when a current of 2 A flows for 5 minutes?", 600),
    ("How much energy is needed to heat 1.5 kg of water from 20 °C to 100 °C?", 502320),
    ("A 2 kW kettle heats 1.5 kg of water from 20 °C to 100 °C. How long does it take?", 251.16),
    ("What moment does a force of 20 N produce at a distance of 0.3 m from the pivot?", 6),
    ("A car goes round a bend of radius 50 m at 10 m/s. What is its acceleration?", 2),
    (
        "A 1000 kg car goes round a circular bend of radius 50 m at 10 m/s. What is the centripetal force?",
        2000,
    ),
    ("u = 5 m/s, a = 2 m/s², t = 3 s. Find v", 11),
    ("If V = 12 V and R = 4 Ω, find I", 3),
    ("A cyclist speeds up from 4 m/s to 10 m/s in 3 s. How far do they travel?", 21),
    ("A car starts from rest and accelerates at 3 m/s² for 5 s. How fast is it going?", 15),
    ("A car starts from rest and accelerates at 3 m/s² for 5 s. How far does it travel?", 37.5),
    (
        "A plane needs to reach 80 m/s on a runway 1600 m long, starting from rest. What acceleration does it need?",
        2,
    ),
    ("A train decelerates at 0.5 m/s² from 20 m/s. How long does it take to stop?", 40),
    ("A capacitor of 100 µF is charged to 12 V. What is the charge?", 0.0012),
    ("What voltage is needed to push 3 A through 8 ohms?", 24),
    ("A 0.5 kg ball has 100 J of kinetic energy. How fast is it moving?", 20),
    ("What power is needed to push a car with a force of 500 N at 10 m/s?", 5000),
    (
        "A block is pushed with 20 N on a frictionless surface and has a mass of 4 kg. What is its acceleration?",
        5,
    ),
    ("Ignoring air resistance, how long does a rock take to fall 45 m?", 3.029),
    ("What force stops a 1500 kg car moving at 25 m/s in 5 s?", -7500),
    ("A stone falls from a bridge and hits the water 2.5 s later. How high is the bridge?", 30.66),
    ("A rocket accelerates upward at 15 m/s² for 10 s from rest. How high does it get?", 750),
    ("A 0.16 kg ball changes velocity from 30 m/s to 0 in 0.1 s. What force acts?", -48),
    ("How long does a car take to go from 0 to 100 km/h with an acceleration of 5 m/s²?", 5.556),
    ("An aeroplane lands at 60 m/s and stops in 30 s. What distance does it cover?", 900),
    ("With what speed must a ball be thrown upward to reach a height of 20 m?", 19.81),
    ("A coin is dropped down a well and splashes after 2 s. How deep is the well?", 19.62),
    ("Light takes 500 s to reach Earth from the Sun. How far away is the Sun?", 149900000000.0),
    ("A woman weighing 600 N stands on an area of 1 cm². What is the pressure?", 6000000.0),
    ("A 60 kg person climbs 3 m of stairs in 4 s. What power do they develop?", 441.45),
    ("A 1.2 kW hairdryer is used for 10 min at 240 V. What charge flows?", 3000),
    ("A torque of 50 N m is applied with a wrench 25 cm long. What force is needed?", 200),
    (
        "A car skids to a stop in 40 m with a deceleration of 5 m/s². What was its initial speed?",
        20,
    ),
]
DECLINED: list[str] = [
    "What is force?",
    "Explain Newton's second law",
    "hello",
    "What is 2 + 2?",
    "molar mass of H2O",
    "What is the difference between speed and velocity?",
    "A 5 kg box is pushed with 20 N against a friction force of 5 N. What is its acceleration?",
    "A 5 kg box slides down a 30° slope. What is its acceleration?",
    "A 2 kg ball moving at 3 m/s collides with a 1 kg ball at rest. What is the final velocity?",
    "A ball is thrown at 20 m/s at an angle of 30 degrees. How far does it go?",
    "A ball is thrown horizontally at 10 m/s from a 20 m cliff. How far does it land?",
    "Two cars travel at 20 m/s and 30 m/s. How far apart are they after 10 s?",
    "A car accelerates from rest at 2 m/s² for 5 s and then travels at a constant speed for 10 s. How far does it go?",
    "A ball is thrown up at 20 m/s. How long is it in the air?",
    "A 60% efficient motor lifts a 50 kg load by 10 m in 5 s. What is the input power?",
    "How much energy is needed to melt 2 kg of ice?",
    "What is the speed of light?",
    "Who was Isaac Newton?",
    "A car has 4 wheels and moves at 20 m/s. How far does it go in 10 s?",
    "A 5 kg box moves at 3 m/s for 4 s. What is its kinetic energy?",
    "A lift of mass 500 kg is pulled up with a force of 6000 N. What is its acceleration?",
    "A rocket of mass 1000 kg has a thrust force of 20000 N. What is its acceleration as it lifts off?",
    "A car travels 100 m in 5 s and 200 m in 8 s. What is its average speed?",
    "What is the current in a 10 Ω resistor in series with a 5 Ω resistor and a 12 V battery, and the power?",
    "Find the acceleration and the distance if a car goes from rest to 20 m/s in 10 s.",
    "What is the gravitational force between a 5 kg and a 10 kg mass 2 m apart?",
    "A box is pulled with 10 N to the left and 25 N to the right. What is the net force?",
    "What is the temperature after heating 2 kg of water with 5000 J?",
    "Convert 5 kg to metres",
    "How many moles are in 5 g of NaCl?",
    "A 10 N force lifts a 0.5 kg book. What is its acceleration?",
    "How heavy is a 10 kg box on Mars?",
    "A man weighs 700 N. What is the pressure if he stands on one foot?",
    "What is the density of water?",
    "A bullet at 300 m/s stops in 5 cm of wood. What force stops it?",
    "A skydiver of mass 80 kg falls at a constant speed of 50 m/s. What is the drag force?",
    "A 1000 kg car travels at 20 m/s for 5 s. What is its momentum?",
    "A tuning fork vibrates at 440 Hz. What is the wavelength?",
    "A stone is dropped from a cliff and hits the water after 3 s. How deep is the water?",
    "A car accelerates at 2 m/s² from 10 m/s. What is its speed?",
    "A 3 kg object moving at 4 m/s speeds up. What work is done?",
    "A wire of length 2 m has resistance 4 Ω. What is the resistance of 1 m?",
    "A fan uses 50 W. What is the current?",
    "A ball is dropped from 45 m. How far does it fall in the last second?",
    "A train 200 m long crosses a 300 m bridge at 20 m/s. How long does it take?",
    "What is the kinetic energy of a car moving at 20 m/s?",
]
CONVERTED: list[tuple[str, float]] = [
    ("convert 72 km/h to m/s", 20),
    ("What is 5 miles in km?", 8.04672),
    ("How many joules are in 3 kWh?", 10800000.0),
    ("convert 25 C to K", 298.15),
    ("100 °F to °C", 37.7778),
    ("Convert 2.5 g/cm³ to kg/m³", 2500),
    ("how many seconds are in 2 days?", 172800),
]
RESISTORS: list[tuple[str, float]] = [
    ("What is the total resistance of 4 ohm and 6 ohm resistors in parallel?", 2.4),
    ("Resistors of 10 Ω, 20 Ω and 30 Ω are in series. What is the total resistance?", 60),
    (
        "A 3 Ω and a 6 Ω resistor are connected in parallel to a 12 V battery. What is the total current?",
        6,
    ),
]


@pytest.fixture(scope="module")
def registry() -> ToolRegistry:
    return default_registry(load_plugins=False)


def ask(registry: ToolRegistry, question: str) -> tuple[str, float, str]:
    tool = registry.find(question, Subject.PHYSICS)
    assert tool is not None, "no tool matched"
    result = tool.run(question)
    data = result.data
    value = data.get("value", data.get("current", data.get("resistance")))
    assert isinstance(value, float)
    return tool.name, value, result.answer


@pytest.mark.parametrize("tool", physics_tools(), ids=lambda t: t.name)
def test_contract(tool: object) -> None:
    assert_valid_tool(tool)


class TestUnits:
    @pytest.mark.parametrize(
        ("text", "factor", "like"),
        [
            ("km/h", 1 / 3.6, "m/s"),
            ("kilometres per hour", 1 / 3.6, "m/s"),
            ("m/s/s", 1, "m/s²"),
            ("metres per second squared", 1, "m/s^2"),
            ("m s⁻²", 1, "m/s2"),
            ("kg m/s", 1, "N s"),
            ("J/kg K", 1, "J kg^-1 K^-1"),
            ("J/(kg °C)", 1, "J/(kg K)"),
            ("g/cm³", 1000, "kg/m³"),
            ("cubic centimetres", 1e-6, "m³"),
            ("kWh", 3.6e6, "J"),
            ("μF", 1e-6, "F"),
            ("kΩ", 1000, "ohms"),
            ("mhz", 1e6, "Hz"),
            ("mph", 0.44704, "m/s"),
        ],
    )
    def test_reads(self, text: str, factor: float, like: str) -> None:
        unit = parse_unit(text)
        assert unit.factor == pytest.approx(factor)
        assert unit.dims == parse_unit(like).dims

    @pytest.mark.parametrize("text", ["", "bananas", "a", "in", "m/s fast"])
    def test_rejects(self, text: str) -> None:
        with pytest.raises(UnitError):
            parse_unit(text)

    @pytest.mark.parametrize(
        ("text", "unit"), [("m in 2 s", "m"), ("kg A force", "kg"), ("N m of torque", "N·m")]
    )
    def test_stops_at_the_next_word(self, text: str, unit: str) -> None:
        found = read_unit(text)
        assert found is not None
        assert found[0].text == unit

    def test_case_tells_milli_from_mega(self) -> None:
        assert parse_unit("mW").factor == pytest.approx(1e-3)
        assert parse_unit("MW").factor == pytest.approx(1e6)

    def test_adding_different_things_is_an_error(self) -> None:
        with pytest.raises(UnitError, match="same kind"):
            parse_unit("m").quantity(1) + parse_unit("s").quantity(1)
        with pytest.raises(UnitError, match="zero"):
            Quantity(1) / Quantity(0)
        with pytest.raises(UnitError, match="square root"):
            Quantity(-1).sqrt()


class TestFormulas:
    @pytest.mark.parametrize("formula", FORMULAS, ids=lambda f: ",".join(f.solved))
    def test_every_rearrangement_agrees_in_value_and_unit(self, formula: Formula) -> None:
        rng = random.Random(1)
        first = next(iter(formula.solved))
        for _ in range(20):
            values = {
                v: Quantity(rng.uniform(1, 5), VARIABLES[v].dims)
                for v in formula.variables
                if v != first
            }
            values[first] = evaluate(formula.solved[first], values)
            for variable, expression in formula.solved.items():
                assert variables_in(expression) | {variable} == formula.variables
                found = evaluate(expression, values)
                assert found.dims == VARIABLES[variable].dims
                assert found.value == pytest.approx(values[variable].value)

    def test_each_variable_has_its_own_si_unit(self) -> None:
        for variable in VARIABLES.values():
            unit = parse_unit(variable.unit)
            assert unit.dims == variable.dims
            assert unit.factor == 1
            assert unit.dims != NONE

    @pytest.mark.parametrize(
        ("value", "text"),
        [
            (0, "0"),
            (12345, "12345"),
            (1 / 3, "0.3333"),
            (-9.81, "−9.81"),
            (299792458, "2.998 × 10⁸"),
            (1.5e-7, "1.5 × 10⁻⁷"),
        ],
    )
    def test_numbers(self, value: float, text: str) -> None:
        assert number(value) == text


class TestSolver:
    def test_does_not_ignore_a_value(self) -> None:
        known = {
            name: Quantity(2, VARIABLES[name].dims) for name in ("mass", "acceleration", "voltage")
        }
        with pytest.raises(SolveError, match="exactly those values"):
            solve("force", known)

    def test_refuses_when_ways_disagree(self) -> None:
        """4 A at 10 V through 5 Ω can't be: V = IR says 2 A."""
        known = {
            "current": Quantity(4, VARIABLES["current"].dims),
            "voltage": Quantity(10, VARIABLES["voltage"].dims),
            "resistance": Quantity(5, VARIABLES["resistance"].dims),
        }
        with pytest.raises(SolveError):
            solve("power", known)


class TestProblems:
    @pytest.mark.parametrize(("question", "expected"), SOLVED)
    def test_solves(self, registry: ToolRegistry, question: str, expected: float) -> None:
        name, value, _ = ask(registry, question)
        assert name == "physics"
        assert value == pytest.approx(expected, rel=2e-3)

    @pytest.mark.parametrize("question", DECLINED)
    def test_leaves_the_rest_to_the_model(self, registry: ToolRegistry, question: str) -> None:
        assert registry.find(question, Subject.PHYSICS) is None

    def test_shows_the_working(self, registry: ToolRegistry) -> None:
        question = "A 1000 kg car accelerates from rest to 72 km/h in 10 s. What force is needed?"
        _, _, answer = ask(registry, question)
        assert "F = **2000 N**" in answer
        assert "v = 72 km/h = 20 m/s" in answer
        assert "a = (v − u) / t = (20 m/s − 0 m/s) / 10 s = 2 m/s²" in answer
        assert "F = m × a = 1000 kg × 2 m/s² = 2000 N" in answer

    def test_answers_in_the_unit_asked_for(self, registry: ToolRegistry) -> None:
        _, _, answer = ask(registry, "A car travels 150 km in 2.5 h. What is its speed in km/h?")
        assert "**60 km/h**" in answer

    def test_says_what_it_assumed(self, registry: ToolRegistry) -> None:
        _, _, answer = ask(registry, "A 2 kg ball is dropped from 10 m. How fast does it land?")
        assert "Air resistance is ignored" in answer
        assert "mass doesn't matter" in answer
        _, _, answer = ask(registry, "What is the weight of a 70 kg person?")
        assert "I used g = 9.81 m/s²" in answer

    def test_running_an_unreadable_question_explains(self) -> None:
        with pytest.raises(ValueError, match="one thing to find"):
            physics_tools()[2].run("What is force?")
        with pytest.raises(ValueError, match="one thing to find"):
            physics_tools()[2].run("What is the force? " * 100)


class TestArguments:
    def test_typed_call(self, registry: ToolRegistry) -> None:
        known = [
            {"quantity": "mass", "value": 1000, "unit": "kg"},
            {"quantity": "final_speed", "value": 72, "unit": "km/h"},
            {"quantity": "time", "value": 10, "unit": "s"},
        ]
        result = registry.call(
            "physics", {"find": "force", "known": known, "starts_from_rest": True}
        )
        assert result.data["value"] == pytest.approx(2000)

    def test_gravity_is_added(self, registry: ToolRegistry) -> None:
        known = [{"quantity": "mass", "value": 2, "unit": "kg"}]
        result = registry.call("physics", {"find": "weight", "known": known})
        assert result.data["value"] == pytest.approx(19.62)

    def test_wrong_unit(self, registry: ToolRegistry) -> None:
        known = [{"quantity": "mass", "value": 2, "unit": "m"}]
        with pytest.raises(ToolError, match="can't be measured in m"):
            registry.call("physics", {"find": "weight", "known": known})

    def test_unknown_quantity(self, registry: ToolRegistry) -> None:
        known = [{"quantity": "charm", "value": 2, "unit": "m"}]
        with pytest.raises(ToolInputError, match="unknown quantity"):
            registry.call("physics", {"find": "weight", "known": known})

    def test_the_model_can_choose_it(self, registry: ToolRegistry) -> None:
        reply = (
            '{"tool": "physics", "arguments": {"find": "weight", "known": '
            '[{"quantity": "mass", "value": 12, "unit": "kg"}]}}'
        )
        caller = ToolCaller(FakeProvider(json_replies=[reply]), registry)
        choice = caller.choose("pull of the Earth on my 12 kg dog?", Subject.PHYSICS)
        assert choice is not None
        assert "117.72 N" in choice.result.answer


class TestConversion:
    @pytest.mark.parametrize(("question", "expected"), CONVERTED)
    def test_converts(self, registry: ToolRegistry, question: str, expected: float) -> None:
        name, value, _ = ask(registry, question)
        assert name == "convert_units"
        assert value == pytest.approx(expected, rel=1e-5)

    def test_errors(self, registry: ToolRegistry) -> None:
        with pytest.raises(ToolError, match="different things"):
            registry.call("convert_units", {"value": 5, "from_unit": "kg", "to_unit": "m"})
        with pytest.raises(ToolError, match="absolute zero"):
            registry.call("convert_units", {"value": -300, "from_unit": "°C", "to_unit": "K"})
        with pytest.raises(ToolError, match="don't know the unit"):
            registry.call("convert_units", {"value": 5, "from_unit": "kg", "to_unit": "blob"})

    def test_works_in_chemistry_but_suggests_physics(self, registry: ToolRegistry) -> None:
        tool = registry.find("convert 25 °C to K", Subject.CHEM)
        assert tool is not None
        assert tool.name == "convert_units"
        assert registry.guess_subject("convert 5 miles to km") is Subject.PHYSICS


class TestResistors:
    @pytest.mark.parametrize(("question", "expected"), RESISTORS)
    def test_combines(self, registry: ToolRegistry, question: str, expected: float) -> None:
        name, value, _ = ask(registry, question)
        assert name == "combine_resistors"
        assert value == pytest.approx(expected)

    @pytest.mark.parametrize(
        "question",
        [
            "A 3 Ω and a 6 Ω resistor are in parallel with a 12 V battery. "
            "What current flows through the 3 Ω resistor?",
            "What is the voltage across each of a 3 Ω and a 6 Ω resistor in series on 9 V?",
            "What is the resistance of a 4 Ω resistor in series?",
        ],
    )
    def test_leaves_single_branches_to_the_model(
        self, registry: ToolRegistry, question: str
    ) -> None:
        assert registry.find(question, Subject.PHYSICS) is None

    def test_rejects_zero(self, registry: ToolRegistry) -> None:
        with pytest.raises(ToolInputError, match="more than 0"):
            registry.call("combine_resistors", {"resistances": [0, 5], "arrangement": "parallel"})


class TestPractice:
    def test_generated_questions_match_the_chat_answers(self, registry: ToolRegistry) -> None:
        bank = QuestionBank.load(BUILTIN_PACKS_DIR)
        rng = random.Random(0)
        for skill in bank.skills_for(Subject.PHYSICS):
            assert bank.is_generated(skill.id)
            for _ in range(20):
                question = bank._generators[skill.id].generate(rng)
                assert isinstance(question, Numeric)
                assert bank.get(question.id) == question
                assert grade(question, f"{question.answer} {question.unit}").correct
                _, value, _ = ask(registry, question.prompt)
                assert math.isclose(value, question.answer, rel_tol=1e-4)

    @pytest.mark.parametrize(
        ("answer", "correct"),
        [
            ("19.6 m/s", True),
            ("70.6 km/h", True),
            ("19.6", True),
            ("19.6 metres per second", True),
            ("19.6 kg", False),
            ("19.6 m", False),
            ("70.6 m/s", False),
        ],
    )
    def test_grading_understands_units(self, answer: str, correct: bool) -> None:
        question = QuestionBank.load(BUILTIN_PACKS_DIR).get("phys-motion-fall")
        assert question is not None
        assert grade(question, answer).correct is correct

    def test_metres_are_not_molar(self) -> None:
        question = Numeric(id="q", skill="s", prompt="?", answer=5, unit="m")
        assert grade(question, "500 cm").correct
        assert not grade(question, "5 mol/L").correct
