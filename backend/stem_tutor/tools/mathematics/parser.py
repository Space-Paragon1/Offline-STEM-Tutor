"""A small, safe parser from student notation to SymPy.

SymPy's own ``sympify`` and ``parse_expr`` run ``eval`` on the text, which would
let anyone who can reach the API (or a language model choosing arguments) run
Python. This recursive-descent parser only ever builds expressions from the
functions listed here, and bounds powers and factorials so that ``9^9^9`` is an
error message instead of a frozen computer.

It accepts what students write: implicit multiplication (``2x``, ``3(x+1)``,
``x sin x``), ``^`` or ``**`` for powers, ``|x|``, ``sin^2(x)``, ``ln``, ``√``
and ``π``. Decimals become exact fractions.
"""

from __future__ import annotations

import re
from collections.abc import Callable
from typing import Any

import sympy as sp

from stem_tutor.tools.mathematics.text import FUNCTION_NAMES, GREEK, normalize

MAX_LENGTH = 300
MAX_DEPTH = 40
MAX_EXPONENT = 100
MAX_NUMBER_BITS = 20_000
MAX_FACTORIAL = 500


class MathError(ValueError):
    """Something the student should be told."""


FUNCTIONS: dict[str, Callable[..., Any]] = {
    "sin": sp.sin, "cos": sp.cos, "tan": sp.tan,
    "sec": sp.sec, "csc": sp.csc, "cot": sp.cot,
    "asin": sp.asin, "acos": sp.acos, "atan": sp.atan,
    "arcsin": sp.asin, "arccos": sp.acos, "arctan": sp.atan,
    "sinh": sp.sinh, "cosh": sp.cosh, "tanh": sp.tanh,
    "ln": sp.log, "log": lambda x: sp.log(x, 10), "exp": sp.exp,
    "sqrt": sp.sqrt, "cbrt": lambda x: _power(x, sp.Rational(1, 3)), "abs": sp.Abs,
}  # fmt: skip
assert set(FUNCTIONS) == FUNCTION_NAMES

_CONSTANTS = {"pi": sp.pi, "e": sp.E, "i": sp.I, "infinity": sp.oo, "inf": sp.oo, "oo": sp.oo}
_NAMES = sorted([*FUNCTIONS, *GREEK, "pi", "infinity", "inf", "oo"], key=len, reverse=True)
_TOKEN_RE = re.compile(r"\s*(?:(\d+(?:\.\d+)?|\.\d+)|([A-Za-z]+)|(\*\*|[-+*/^()\[\]|!]))")
# Short words that would otherwise be read as a product of letters.
_ENGLISH = frozenset({"and", "for", "in", "is", "it", "of", "or", "the", "to", "if", "at", "as"})
_CLOSER = {"(": ")", "[": "]"}


def _split_word(word: str) -> list[str]:
    """``xsin`` → x, sin. Letters that aren't part of a known name are variables."""
    if word in _CONSTANTS:
        return [word]
    out: list[str] = []
    unknown = 0
    pos = 0
    while pos < len(word):
        name = next((n for n in _NAMES if word.startswith(n, pos)), None)
        if name is None:
            name = word[pos]
            unknown += 1
        out.append(name)
        pos += len(name)
    if unknown > 3 or word.lower() in _ENGLISH:
        raise MathError(f"I don't know what '{word}' means in a math expression.")
    return out


def _tokenize(text: str) -> list[str]:
    tokens: list[str] = []
    pos = 0
    text = text.rstrip()
    while pos < len(text):
        m = _TOKEN_RE.match(text, pos)
        if m is None:
            raise MathError(f"I can't read '{text[pos:].strip()[:1]}' in '{text}'.")
        number, word, symbol = m.groups()
        if word:
            tokens += _split_word(word)
        else:
            tokens.append(number or ("^" if symbol == "**" else symbol))
        pos = m.end()
    return tokens


class _Parser:
    def __init__(self, tokens: list[str], real: bool) -> None:
        self.tokens = tokens
        self.pos = 0
        self.depth = 0
        self.real = real
        self.bars = 0  # open |…| pairs

    def peek(self) -> str | None:
        return self.tokens[self.pos] if self.pos < len(self.tokens) else None

    def take(self) -> str:
        tok = self.peek()
        if tok is None:
            raise MathError("The expression ends too early. Is something missing at the end?")
        self.pos += 1
        return tok

    def expect(self, tok: str) -> None:
        if self.peek() != tok:
            raise MathError(f"There's a missing '{tok}'.")
        self.pos += 1

    def expression(self) -> Any:
        self.depth += 1
        if self.depth > MAX_DEPTH:
            raise MathError("That expression is nested too deeply.")
        value = self.term()
        while self.peek() in ("+", "-"):
            value = value + self.term() if self.take() == "+" else value - self.term()
        self.depth -= 1
        return value

    def term(self) -> Any:
        value = self.unary()
        while True:
            tok = self.peek()
            if tok == "*":
                self.take()
                value = value * self.unary()
            elif tok == "/":
                self.take()
                divisor = self.unary()
                if divisor == 0:
                    raise MathError("That divides by zero.")
                value = value / divisor
            elif self._starts_factor(tok):  # implicit multiplication
                value = value * self.power()
            else:
                return value

    def _starts_factor(self, tok: str | None) -> bool:
        if tok is None or tok in "+-*/^)]!":
            return False
        return tok != "|" or self.bars == 0

    def unary(self) -> Any:
        sign = 1
        while self.peek() in ("+", "-"):
            if self.take() == "-":
                sign = -sign
        return sign * self.power()

    def power(self) -> Any:
        base = self.postfix()
        if self.peek() == "^":
            self.take()
            self.depth += 1
            if self.depth > MAX_DEPTH:
                raise MathError("That expression is nested too deeply.")
            exponent = self.unary()  # right-associative; allows x^-1
            self.depth -= 1
            return _power(base, exponent)
        return base

    def postfix(self) -> Any:
        value = self.atom()
        while self.peek() == "!":
            self.take()
            if not (value.is_Integer and 0 <= value <= MAX_FACTORIAL):
                raise MathError(f"Factorials need a whole number from 0 to {MAX_FACTORIAL}.")
            value = sp.factorial(value)
        return value

    def atom(self) -> Any:
        tok = self.take()
        if tok[0].isdigit() or tok[0] == ".":
            return sp.Rational(tok)
        if tok in _CLOSER:
            bars, self.bars = self.bars, 0
            value = self.expression()
            self.bars = bars
            self.expect(_CLOSER[tok])
            return value
        if tok == "|":
            self.bars += 1
            value = self.expression()
            self.expect("|")
            self.bars -= 1
            return sp.Abs(value)
        if tok in FUNCTIONS:
            return self.function(tok)
        if tok in _CONSTANTS:
            return _CONSTANTS[tok]
        if tok.isalpha():
            return sp.Symbol(tok, real=True) if self.real else sp.Symbol(tok)
        raise MathError(f"I didn't expect '{tok}' there.")

    def function(self, name: str) -> Any:
        exponent = None
        if self.peek() == "^":  # sin^2(x) means (sin x)^2
            self.take()
            negative = self.peek() == "-"
            if negative:
                self.take()
            exponent = -self.atom() if negative else self.atom()
            if exponent == -1 and name in ("sin", "cos", "tan"):  # sin^-1 is the inverse
                name, exponent = "a" + name, None
        if self.peek() in _CLOSER:
            arg = self.atom()
        else:  # sin 2x: everything up to the next + or - or function
            arg = self.unary()
            while (tok := self.peek()) and self._starts_factor(tok) and tok not in FUNCTIONS:
                arg = arg * self.power()
        value = FUNCTIONS[name](arg)
        return value if exponent is None else _power(value, exponent)


def _power(base: Any, exponent: Any) -> Any:
    if exponent.is_number:
        size = abs(complex(exponent.evalf(15))) if exponent.is_finite else 0.0
        if base.is_Rational:
            bits = max(int(base.p).bit_length(), int(base.q).bit_length())
            if bits > 1 and size * bits > MAX_NUMBER_BITS:
                raise MathError("That power is too large to work out.")
        elif size > MAX_EXPONENT:
            raise MathError(f"Powers above {MAX_EXPONENT} are too large to work with here.")
    if base == 0 and exponent.is_negative:
        raise MathError("That divides by zero.")
    if base.is_Rational and base.is_negative and exponent.is_Rational and exponent.q % 2 == 1:
        # The real root, as in school: (-8)^(1/3) is -2, not a complex number.
        return (-1) ** exponent.p * (-base) ** exponent
    return base**exponent


def parse(text: str, *, real: bool = False) -> Any:
    """Parse one expression (no ``=``)."""
    if len(text) > MAX_LENGTH:
        raise MathError(f"Keep expressions under {MAX_LENGTH} characters.")
    text = normalize(text).strip()
    if not text:
        raise MathError("There's no expression to work with.")
    parser = _Parser(_tokenize(text), real)
    value = parser.expression()
    leftover = parser.peek()
    if leftover is not None:
        raise MathError(f"I didn't expect '{leftover}' in '{text}'.")
    if value.has(sp.zoo, sp.nan):
        raise MathError("That divides by zero.")
    return value


def parse_equation(text: str) -> tuple[Any, Any]:
    """Parse ``left = right``."""
    if re.search(r"[<>≤≥]", text):
        raise MathError("I can solve equations with '=', but not inequalities yet.")
    sides = text.replace("==", "=").split("=")
    if len(sides) != 2:
        raise MathError("Write one equation with a single '=', e.g. x^2 - 5x + 6 = 0.")
    return parse(sides[0]), parse(sides[1])


def parse_variable(name: str, *, real: bool = False) -> Any:
    name = normalize(name).strip()
    if not ((len(name) == 1 and name.isalpha() and name not in "ei") or name in GREEK):
        raise MathError("The variable should be a single letter such as x (not e or i).")
    return sp.Symbol(name, real=True) if real else sp.Symbol(name)
