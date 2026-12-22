"""The math tools: typed arguments, and reading them out of a question."""

from __future__ import annotations

import re
from typing import Any, Literal

from pydantic import BaseModel, Field, ValidationError, model_validator

from stem_tutor.core.types import Subject
from stem_tutor.tools.base import ToolResult
from stem_tutor.tools.mathematics.client import WORKER
from stem_tutor.tools.mathematics.text import (
    find_equations,
    find_expression,
    math_runs,
    spoken_to_symbols,
)

_MATH = frozenset({Subject.MATH})
_EXPRESSION = "Expression in plain notation, e.g. 'x^2 sin(x)'."
_VARIABLE_RE = re.compile(
    r"\b(?:with\s+respect\s+to|w\.?r\.?t\.?|for|find)\s+([a-df-hj-zA-Z])\b(?!\s*[(=])"
)
# One number, constant or simple expression, for limits and points: 3, -1, pi/2, infinity
_POINT = r"([-+]?\s*(?:infinity|inf\b|[\w.]+(?:\s*[/*^]\s*[\w.]+)*))"

Expression = Field(min_length=1, max_length=300, description=_EXPRESSION)
Variable = Field(None, max_length=10, description="Variable, if there is more than one letter.")


def _variable(text: str) -> str | None:
    m = _VARIABLE_RE.search(text)
    return m.group(1) if m else None


class _MathTool:
    """Shared plumbing: a subclass says which topic it covers and how to read a question."""

    name: str
    description: str
    subjects = _MATH
    args_model: type[BaseModel]
    operation: str

    def parse(self, text: str) -> dict[str, Any] | None:
        """Arguments found in the question, or None if the question isn't for this tool."""
        raise NotImplementedError

    def matches(self, question: str) -> bool:
        return self.parse(spoken_to_symbols(question)) is not None

    def run(self, question: str) -> ToolResult:
        found = self.parse(spoken_to_symbols(question))
        if found is None:
            raise ValueError("I couldn't find an expression to work with in the question.")
        try:
            args = self.args_model.model_validate(found)
        except ValidationError:
            raise ValueError("That expression is too long for me to work with.") from None
        return self.invoke(args)

    def invoke(self, args: BaseModel) -> ToolResult:
        return WORKER.call(self.operation, **args.model_dump())


class SolveArgs(BaseModel):
    equation: str = Field(
        min_length=3,
        max_length=600,
        description="Equation with '=', e.g. 'x^2 - 5x + 6 = 0'. Separate a system with ';'.",
    )
    variable: str | None = Variable


class SolveTool(_MathTool):
    name = "solve_equation"
    description = "Solves an equation, or a system of equations, exactly and shows the steps."
    args_model = SolveArgs
    operation = "solve"

    _topic = re.compile(r"\bsolve\b|\broots?\s+of\b|\bzeros?\s+of\b|\bfind\s+[a-z]\b|"
                        r"\bwhat\s+is\s+[a-z]\b|\bvalues?\s+of\s+[a-z]\b", re.I)  # fmt: skip

    def parse(self, text: str) -> dict[str, Any] | None:
        if not self._topic.search(text):
            return None
        equations = find_equations(text)
        if not equations:
            # "roots of x^2 - 4" means x^2 - 4 = 0
            m = re.search(r"\b(?:roots?|zeros?)\s+of\b(.*)", text, re.I | re.S)
            expression = find_expression(m.group(1)) if m else None
            if not expression or not re.search(r"[a-zA-Z]", expression):
                return None
            equations = [f"{expression} = 0"]
        elif not any(re.search(r"[a-zA-Z]", e) for e in equations):
            return None
        return {"equation": "; ".join(equations), "variable": _variable(text)}


class DifferentiateArgs(BaseModel):
    expression: str = Expression
    variable: str | None = Variable
    order: int = Field(1, ge=1, le=5, description="1 for the first derivative, 2 for the second…")
    at: str | None = Field(None, max_length=60, description="Point to evaluate at, if asked.")


class DifferentiateTool(_MathTool):
    name = "differentiate"
    description = "Differentiates an expression and shows which rule each step uses."
    args_model = DifferentiateArgs
    operation = "differentiate"

    _topic = re.compile(r"\bderivatives?\b|\bdifferentiate\b|\bd\s*/\s*d[a-z]\b", re.I)
    _orders = (("second", 2), ("third", 3), ("fourth", 4), ("2nd", 2), ("3rd", 3))

    def parse(self, text: str) -> dict[str, Any] | None:
        if not self._topic.search(text):
            return None
        order = next((n for word, n in self._orders if re.search(rf"\b{word}\b", text, re.I)), 1)
        variable = _variable(text)
        m = re.search(r"\bd\s*/\s*d([a-z])\b", text)
        if m:
            variable = m.group(1)
            text = text[: m.start()] + " " + text[m.end() :]
        at = None
        m = re.search(r"\b(?:at|when|where)\s+(?:[a-z]\s*=\s*)?" + _POINT, text)
        if m and re.search(r"\d|pi", m.group(1)):
            at, text = m.group(1), text[: m.start()] + " ; " + text[m.end() :]
        text = re.sub(r"\b(?:2nd|3rd)\b|" + _VARIABLE_RE.pattern, " ; ", text)
        expression = find_expression(text)
        if expression is None:
            return None
        return {"expression": expression, "variable": variable, "order": order, "at": at}


class IntegrateArgs(BaseModel):
    expression: str = Expression
    variable: str | None = Variable
    lower: str | None = Field(None, max_length=60, description="Lower limit (definite only).")
    upper: str | None = Field(None, max_length=60, description="Upper limit (definite only).")

    @model_validator(mode="after")
    def _both_limits(self) -> IntegrateArgs:
        if (self.lower is None) != (self.upper is None):
            raise ValueError("give both lower and upper, or neither")
        return self


class IntegrateTool(_MathTool):
    name = "integrate"
    description = "Finds an antiderivative or a definite integral, checked independently."
    args_model = IntegrateArgs
    operation = "integrate"

    _topic = re.compile(r"\bintegra(?:l|ls|te)\b|\banti-?derivative\b|∫", re.I)
    _limits = re.compile(rf"\b(?:from|between)\s+{_POINT}\s+(?:to|and)\s+{_POINT}")

    def parse(self, text: str) -> dict[str, Any] | None:
        if not self._topic.search(text):
            return None
        text = text.replace("∫", " ; ")
        variable = _variable(text)
        lower = upper = None
        m = self._limits.search(text)
        if m:
            lower, upper = m.groups()
            text = text[: m.start()] + " ; " + text[m.end() :]
        m = re.search(r"(?<![a-zA-Z])d([a-z])\b", text)
        if m:
            variable = m.group(1)
            text = text[: m.start()] + " ; " + text[m.end() :]
        text = _VARIABLE_RE.sub(" ; ", text)
        expression = find_expression(text)
        if expression is None:
            return None
        return {"expression": expression, "variable": variable, "lower": lower, "upper": upper}


class LimitArgs(BaseModel):
    expression: str = Expression
    to: str = Field(min_length=1, max_length=60, description="Point, e.g. '0' or 'infinity'.")
    variable: str | None = Variable
    side: Literal["both", "left", "right"] = "both"


class LimitTool(_MathTool):
    name = "limit"
    description = "Finds the limit of an expression at a point or at infinity."
    args_model = LimitArgs
    operation = "limit"

    _topic = re.compile(r"\blim(?:its?)?\b", re.I)
    _approach = re.compile(
        r"(?:\bas\s+)?\b([a-z])\s*(?:->|→|\bapproaches\b|\btends\s+to\b|\bgoes\s+to\b)\s*"
        + _POINT + r"(\s*[-+](?!\s*[\w(]))?"
    )  # fmt: skip

    def parse(self, text: str) -> dict[str, Any] | None:
        m = self._approach.search(text)
        if not self._topic.search(text) or not m:
            return None
        variable, to, sign = m.groups()
        rest = text[: m.start()] + " ; " + text[m.end() :]
        side = "both"
        if re.search(r"\bfrom\s+(?:the\s+)?left\b", text, re.I) or (sign and "-" in sign):
            side = "left"
        elif re.search(r"\bfrom\s+(?:the\s+)?(?:right|above)\b", text, re.I) or sign:
            side = "right"
        expression = find_expression(re.sub(r"\blim\b", " ; ", rest))
        if expression is None:
            return None
        return {"expression": expression, "to": to, "variable": variable, "side": side}


class SimplifyArgs(BaseModel):
    expression: str = Field(
        min_length=1, max_length=300, description="Expression or arithmetic, e.g. '3/4 + 5/6'."
    )
    operation: Literal["simplify", "factor", "expand"] = "simplify"


class SimplifyTool(_MathTool):
    name = "simplify"
    description = "Simplifies, factors or expands an expression, or evaluates arithmetic exactly."
    args_model = SimplifyArgs
    operation = "simplify"

    _verbs = re.compile(
        r"\b(simplify|factori[sz]e|factor|expand|evaluate|calculate|compute|work\s+out)\b", re.I
    )
    _what_is = re.compile(r"^\s*(?:what(?:'s|\s+is)\s+)?(.*?)[\s?.=]*$", re.I | re.S)

    def parse(self, text: str) -> dict[str, Any] | None:
        verb = self._verbs.search(text)
        if verb:
            runs = [r for r in math_runs(text[verb.end() :]) if "=" not in r]
            expression = max(runs, key=len, default=None)
            word = verb.group(1).lower()
            operation = "factor" if word.startswith("factor") else word
            if operation != "factor" and operation != "expand":
                operation = "simplify"
        else:
            # "What is 3/4 + 5/6?": only when the whole question is one expression
            m = self._what_is.match(text)
            expression = m.group(1).strip() if m else ""
            operation = "simplify"
            if math_runs(expression) != [expression] or not re.search(r"\d", expression):
                return None
        if not expression or not re.search(r"[-+*/^(!]|sqrt|cbrt|\d.*[a-z]", expression):
            return None
        return {"expression": expression, "operation": operation}


def math_tools() -> list[_MathTool]:
    # "Find the derivative…" and "solve the integral…" name the operation, so the
    # specific tools come before the general ones.
    return [LimitTool(), IntegrateTool(), DifferentiateTool(), SolveTool(), SimplifyTool()]
