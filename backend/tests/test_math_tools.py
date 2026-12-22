from __future__ import annotations

import math
from typing import Any

import pytest

from stem_tutor.core.types import Subject
from stem_tutor.tools.base import ToolError, ToolInputError, default_registry
from stem_tutor.tools.mathematics import engine
from stem_tutor.tools.mathematics.client import MathWorker
from stem_tutor.tools.mathematics.parser import MathError, parse
from stem_tutor.tools.mathematics.text import math_runs, spoken_to_symbols
from stem_tutor.tools.testing import assert_valid_tool


class TestParser:
    @pytest.mark.parametrize(
        ("text", "same_as"),
        [
            ("2x", "2*x"),
            ("3(x+1)", "3*x + 3"),
            ("x sin x", "x*sin(x)"),
            ("xsin(x)", "x*sin(x)"),
            ("sin 2x", "sin(2*x)"),
            ("sin x cos x", "sin(x)*cos(x)"),
            ("sin^2(x)", "sin(x)^2"),
            ("sin^-1(x)", "asin(x)"),
            ("-x^2", "-(x^2)"),
            ("2^3^2", "512"),
            ("x**2", "x^2"),
            ("x²", "x^2"),
            ("√(x)", "sqrt(x)"),
            ("2π", "2*pi"),
            ("|x-1|", "abs(x-1)"),
            ("1,000", "1000"),
            ("sin(30°)", "1/2"),
            ("(-8)^(1/3)", "-2"),
        ],
    )
    def test_notation(self, text: str, same_as: str) -> None:
        assert parse(text) == parse(same_as)

    def test_decimals_are_exact(self) -> None:
        assert parse("0.1 + 0.2") == parse("3/10")

    @pytest.mark.parametrize(
        "text",
        [
            "__import__('os').system('id')",
            "x.__class__",
            "lambda: 1",
            "[x for x in y]",
            "exec",
            "x; y",
            "'a'",
        ],
    )
    def test_rejects_code(self, text: str) -> None:
        with pytest.raises(MathError):
            parse(text)

    @pytest.mark.parametrize(
        "text",
        ["9^9^9", "x^1000", "600!", "((2^1000)^1000)^1000", "(" * 100 + "x" + ")" * 100, "x" * 400],
    )
    def test_rejects_huge_work(self, text: str) -> None:
        with pytest.raises(MathError):
            parse(text)

    @pytest.mark.parametrize("text", ["", "x+", "(x", "x)", "1/0", "0^-1", "2..3", "*x"])
    def test_rejects_malformed(self, text: str) -> None:
        with pytest.raises(MathError):
            parse(text)


class TestSolve:
    @pytest.mark.parametrize(
        ("equation", "solutions"),
        [
            ("2x + 3 = 11", ["4"]),
            ("x^2 - 5x + 6 = 0", ["2", "3"]),
            ("x^2 - 2x + 1 = 0", ["1"]),
            ("x^3 - 6x^2 + 11x - 6 = 0", ["1", "2", "3"]),
            ("(x^2-1)/(x-1) = 0", ["-1"]),  # x = 1 makes the denominator zero
            ("sqrt(x+3) = x - 3", ["6"]),  # squaring also gives x = 1
            ("|x-2| = 5", ["-3", "7"]),
            ("e^x = 5", ["log(5)"]),
            ("a x + b = 0", ["-b/a"]),
        ],
    )
    def test_solutions(self, equation: str, solutions: list[str]) -> None:
        assert engine.solve(equation)[1]["solutions"] == solutions

    @pytest.mark.parametrize(
        "equation", ["x + 1 = x + 2", "x/(x-1) = 1/(x-1)", "e^x = 0", "sqrt(x) = -2", "sin(x) = 2"]
    )
    def test_no_solution(self, equation: str) -> None:
        text, data = engine.solve(equation)
        assert data["solutions"] == []
        assert "no" in text.lower()

    def test_identity(self) -> None:
        assert engine.solve("2(x+1) = 2x + 2")[1]["solutions"] == "all"

    def test_complex_solutions_are_labelled(self) -> None:
        text, data = engine.solve("x^2 + x + 1 = 0")
        assert "No real solutions" in text
        assert data["values"] == [None, None]

    def test_trig_gives_one_period_and_the_rule(self) -> None:
        text, data = engine.solve("sin(x) = 1/2")
        assert data["solutions"] == ["pi/6", "5*pi/6"]
        assert data["period"] == "2*pi"
        assert "any whole number" in text

    def test_numeric_fallback_says_so(self) -> None:
        text, data = engine.solve("cos(x) = x")
        assert data["values"] == [pytest.approx(0.7390851332)]
        assert "numerically" in text

    def test_system(self) -> None:
        text, data = engine.solve("x + y = 5; x - y = 1")
        assert data["solutions"] == [{"x": "3", "y": "2"}]
        assert "Substitute" in text

    def test_systems_without_a_single_solution(self) -> None:
        assert engine.solve("x+y=1; x+y=2")[1]["solutions"] == []
        assert "infinitely many" in engine.solve("x+y=1; 2x+2y=2")[0]

    @pytest.mark.parametrize("equation", ["x + 1", "x = 1 = 2", "x > 3", "p + q = 1"])
    def test_errors(self, equation: str) -> None:
        with pytest.raises(MathError):
            engine.solve(equation)


class TestCalculus:
    @pytest.mark.parametrize(
        ("expression", "derivative", "rule"),
        [
            ("x^3 - 4x + 1", "3*x^2 - 4", "Power rule"),
            ("x^2 sin(x)", "x*(x*cos(x) + 2*sin(x))", "Product rule"),
            ("(x^2+1)/(x-1)", "(x^2 - 2*x - 1)/(x - 1)^2", "Quotient rule"),
            ("sin(x^2)", "2*x*cos(x^2)", "Chain rule"),
            ("e^(3x)", "3*exp(3*x)", "exponential rule"),
            ("5", "0", "constant"),
        ],
    )
    def test_derivatives(self, expression: str, derivative: str, rule: str) -> None:
        text, data = engine.differentiate(expression)
        assert data["derivative"] == derivative
        assert rule in text

    def test_second_derivative_at_a_point(self) -> None:
        data = engine.differentiate("x^4", order=2, at="2")[1]
        assert (data["derivative"], data["value"]) == ("12*x^2", "48")

    @pytest.mark.parametrize(
        ("expression", "antiderivative", "method"),
        [
            ("x^2 + 3x", "x^3/3 + 3*x^2/2", "Power rule"),
            ("x e^x", "(x - 1)*exp(x)", "by parts"),
            ("2x cos(x^2)", "sin(x^2)", "Substitution"),
            ("1/x", "log(Abs(x))", "ln|u|"),
            ("1/(x^2+1)", "atan(x)", "arctan"),
        ],
    )
    def test_antiderivatives(self, expression: str, antiderivative: str, method: str) -> None:
        text, data = engine.integrate(expression)
        assert data["antiderivative"] == antiderivative
        assert method in text
        assert "+ C" in text

    @pytest.mark.parametrize(
        ("expression", "lower", "upper", "value"),
        [
            ("x^2", "0", "3", 9.0),
            ("sin(x)", "0", "pi", 2.0),
            ("1/x^2", "1", "infinity", 1.0),
            ("|x|", "-1", "2", 2.5),
            ("e^(-x^2)", "0", "1", 0.746824132812),
            ("x^x", "0", "1", 0.783430510712),  # no antiderivative: numeric
        ],
    )
    def test_definite(self, expression: str, lower: str, upper: str, value: float) -> None:
        data = engine.integrate(expression, lower=lower, upper=upper)[1]
        assert data["approx"] == pytest.approx(value)

    @pytest.mark.parametrize("expression", ["1/x", "1/x^2"])
    def test_diverging_integrals_have_no_value(self, expression: str) -> None:
        # Blindly using F(1) - F(-1) would give 0 and -2 here.
        data = engine.integrate(expression, lower="-1", upper="1")[1]
        assert data["value"] is None
        assert data["diverges"] is True

    @pytest.mark.parametrize(
        ("expression", "to", "side", "value"),
        [
            ("sin(x)/x", "0", "both", "1"),
            ("(x^2-1)/(x-1)", "1", "both", "2"),
            ("(1+1/x)^x", "infinity", "both", "E"),
            ("1/x", "0", "right", "oo"),
            ("1/x", "0", "both", None),
            ("|x|/x", "0", "both", None),
            ("sin(x)", "infinity", "both", None),
        ],
    )
    def test_limits(self, expression: str, to: str, side: str, value: str | None) -> None:
        assert engine.limit(expression, to, side=side)[1]["value"] == value


class TestSimplify:
    @pytest.mark.parametrize(
        ("expression", "operation", "result"),
        [
            ("3/4 + 5/6", "simplify", "19/12"),
            ("sqrt(50)", "simplify", "5*sqrt(2)"),
            ("sin(x)^2 + cos(x)^2", "simplify", "1"),
            ("x^2 - 5x + 6", "factor", "(x - 3)*(x - 2)"),
            ("(x+1)^3", "expand", "x^3 + 3*x^2 + 3*x + 1"),
        ],
    )
    def test_results(self, expression: str, operation: str, result: str) -> None:
        assert engine.simplify(expression, operation)[1]["result"] == result

    def test_keeps_the_restriction_that_cancelling_hides(self) -> None:
        assert r"x \ne 1" in engine.simplify("(x^2-1)/(x-1)")[0]

    def test_factors_integers(self) -> None:
        assert engine.simplify("360", "factor")[1]["factors"] == {"2": 3, "3": 2, "5": 1}


class TestQuestions:
    registry = default_registry(load_plugins=False)

    @pytest.mark.parametrize(
        ("question", "tool", "expected"),
        [
            ("Solve x^2 - 5x + 6 = 0", "solve_equation", {"solutions": ["2", "3"]}),
            ("What is x if 3x = 12?", "solve_equation", {"solutions": ["4"]}),
            ("find the roots of x² − 4", "solve_equation", {"solutions": ["-2", "2"]}),
            (
                "Solve x + y = 5 and x - y = 1",
                "solve_equation",
                {"solutions": [{"x": "3", "y": "2"}]},
            ),
            ("derivative of x squared plus 3x", "differentiate", {"derivative": "2*x + 3"}),
            (
                "differentiate f(x) = ln(x) with respect to x",
                "differentiate",
                {"derivative": "1/x"},
            ),
            ("d/dx (x^3 - 2x)", "differentiate", {"derivative": "3*x^2 - 2"}),
            ("second derivative of x^4 at x = 2", "differentiate", {"value": "48"}),
            ("∫ x² dx", "integrate", {"antiderivative": "x^3/3"}),
            ("integral of sin(x) from 0 to pi", "integrate", {"value": "2"}),
            ("limit of sin(x)/x as x approaches 0", "limit", {"value": "1"}),
            ("lim x->0 (1-cos x)/x^2", "limit", {"value": "1/2"}),
            ("limit of 1/x as x -> 0 from the right", "limit", {"value": "oo"}),
            ("factor x^2 - 5x + 6", "simplify", {"result": "(x - 3)*(x - 2)"}),
            ("What is 3/4 + 5/6?", "simplify", {"result": "19/12"}),
            ("what is the square root of 50?", "simplify", {"result": "5*sqrt(2)"}),
        ],
    )
    def test_reads_question(self, question: str, tool: str, expected: dict[str, Any]) -> None:
        found = self.registry.find(question, Subject.MATH)
        assert found is not None
        assert found.name == tool
        data = found.run(question).data
        assert {k: data[k] for k in expected} == expected

    @pytest.mark.parametrize(
        "question",
        [
            "What is a derivative?",
            "Explain the chain rule",
            "What is a limit?",
            "Why does the integral of a function give area?",
            "how do I solve a quadratic equation?",
            "Can you simplify this for me?",
            "What is 5?",
        ],
    )
    def test_leaves_concepts_to_the_model(self, question: str) -> None:
        assert self.registry.find(question, Subject.MATH) is None

    def test_only_for_math(self) -> None:
        assert self.registry.find("Solve x^2 = 4", Subject.CS) is None

    def test_typed_calls(self) -> None:
        call = self.registry.call
        assert (
            call("integrate", {"expression": "x^2", "lower": "0", "upper": "3"}).data["value"]
            == "9"
        )
        with pytest.raises(ToolInputError, match="both"):
            call("integrate", {"expression": "x^2", "lower": "0"})
        with pytest.raises(ToolError, match="divides by zero"):
            call("simplify", {"expression": "1/0"})

    def test_contract(self) -> None:
        for tool in self.registry:
            assert_valid_tool(tool)

    def test_article_is_not_a_variable(self) -> None:
        assert math_runs("derivative of a function") == []
        assert math_runs(spoken_to_symbols("solve a x + b = 0")) == ["a x + b = 0"]


class TestWorker:
    def test_timeout_kills_the_process_and_the_next_call_works(self) -> None:
        worker = MathWorker(timeout=0.001, startup=0)
        try:
            with pytest.raises(ValueError, match="too long"):
                worker.call("solve", equation="x = 1")
            worker.timeout = 30
            assert worker.call("solve", equation="x = 1").data["solutions"] == ["1"]
        finally:
            worker.close()

    def test_recovers_when_the_process_dies(self) -> None:
        worker = MathWorker()
        try:
            worker.call("simplify", expression="1+1")
            assert worker._proc is not None
            worker._proc.kill()
            worker._proc.wait()
            assert worker.call("simplify", expression="1+1").data["result"] == "2"
        finally:
            worker.close()

    def test_unexpected_errors_are_not_shown(self) -> None:
        worker = MathWorker()
        try:
            with pytest.raises(ValueError, match="couldn't work that one out"):
                worker.call("simplify", nonsense="x")
        finally:
            worker.close()


def test_values_agree_with_floats() -> None:
    data = engine.solve("2x^2 - 3x - 1 = 0")[1]
    assert data["values"] == [
        pytest.approx((3 - math.sqrt(17)) / 4),
        pytest.approx((3 + math.sqrt(17)) / 4),
    ]
