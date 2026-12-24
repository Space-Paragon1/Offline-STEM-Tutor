"""Quantities with units: ``72 km/h`` is 20 m/s, and adding it to 3 kg is an error.

A quantity holds its value in SI units and its dimensions: the powers of metre,
kilogram, second, ampere, kelvin and mole. Arithmetic works on both, so a formula used
wrongly gives an error, or a result in the wrong unit, in place of a wrong number.
"""

from __future__ import annotations

import math
import re
from dataclasses import dataclass
from fractions import Fraction

Dimensions = tuple[Fraction, ...]


def dims(m: int = 0, kg: int = 0, s: int = 0, a: int = 0, k: int = 0, mol: int = 0) -> Dimensions:
    return tuple(Fraction(x) for x in (m, kg, s, a, k, mol))


NONE = dims()


class UnitError(ValueError):
    """The units don't fit together, or the text isn't a unit."""


@dataclass(frozen=True)
class Quantity:
    """A value in SI units, with its dimensions."""

    value: float
    dims: Dimensions = NONE

    def _same(self, other: Quantity) -> None:
        if self.dims != other.dims:
            raise UnitError("only quantities of the same kind can be added")

    def __add__(self, other: Quantity) -> Quantity:
        self._same(other)
        return Quantity(self.value + other.value, self.dims)

    def __sub__(self, other: Quantity) -> Quantity:
        self._same(other)
        return Quantity(self.value - other.value, self.dims)

    def __neg__(self) -> Quantity:
        return Quantity(-self.value, self.dims)

    def __mul__(self, other: Quantity) -> Quantity:
        powers = tuple(a + b for a, b in zip(self.dims, other.dims, strict=True))
        return Quantity(self.value * other.value, powers)

    def __truediv__(self, other: Quantity) -> Quantity:
        if other.value == 0:
            raise UnitError("that would divide by zero")
        powers = tuple(a - b for a, b in zip(self.dims, other.dims, strict=True))
        return Quantity(self.value / other.value, powers)

    def power(self, exponent: int) -> Quantity:
        return Quantity(self.value**exponent, tuple(d * exponent for d in self.dims))

    def sqrt(self) -> Quantity:
        if self.value < 0:
            raise UnitError("that would need the square root of a negative number")
        return Quantity(math.sqrt(self.value), tuple(d / 2 for d in self.dims))


@dataclass(frozen=True)
class Unit:
    """How many SI units one of it is. ``offset`` is for °C and °F, which don't start at 0."""

    text: str
    factor: float
    dims: Dimensions
    offset: float = 0.0

    def quantity(self, value: float) -> Quantity:
        return Quantity(value * self.factor + self.offset, self.dims)

    def difference(self, value: float) -> Quantity:
        """A change of ``value``: 5 °C warmer is 5 K warmer."""
        return Quantity(value * self.factor, self.dims)

    def of(self, quantity: Quantity) -> float:
        """The quantity's value in this unit."""
        if quantity.dims != self.dims:
            raise UnitError(f"that can't be given in {self.text}")
        return (quantity.value - self.offset) / self.factor


# ---------------------------------------------------------------------------
# Known units
# ---------------------------------------------------------------------------

LENGTH, MASS, TIME = dims(m=1), dims(kg=1), dims(s=1)
CURRENT, TEMPERATURE, AMOUNT = dims(a=1), dims(k=1), dims(mol=1)
AREA, VOLUME = dims(m=2), dims(m=3)
SPEED, ACCELERATION = dims(m=1, s=-1), dims(m=1, s=-2)
FORCE, ENERGY, POWER = dims(1, 1, -2), dims(2, 1, -2), dims(2, 1, -3)
PRESSURE, FREQUENCY, CHARGE = dims(-1, 1, -2), dims(s=-1), dims(s=1, a=1)
VOLTAGE, RESISTANCE = dims(2, 1, -3, -1), dims(2, 1, -3, -2)
CAPACITANCE = dims(-2, -1, 4, 2)

ZERO_C = 273.15

# symbol, names, size in SI units, dimensions, SI prefixes it takes
_TABLE: tuple[tuple[str, str, float, Dimensions, str], ...] = (
    ("m", "metre meter", 1, LENGTH, "GMkdcmµnp"),
    ("g", "gram gramme", 1e-3, MASS, "Mkmµn"),
    ("s", "second sec", 1, TIME, "mµnp"),
    ("A", "ampere amp", 1, CURRENT, "kmµn"),
    ("K", "kelvin", 1, TEMPERATURE, "m"),
    ("mol", "mole", 1, AMOUNT, "kmµ"),
    ("N", "newton", 1, FORCE, "Mkmµ"),
    ("J", "joule", 1, ENERGY, "GMkmµ"),
    ("W", "watt", 1, POWER, "GMkmµ"),
    ("Pa", "pascal", 1, PRESSURE, "GMkm"),
    ("Hz", "hertz", 1, FREQUENCY, "GMkm"),
    ("C", "coulomb", 1, CHARGE, "kmµnp"),
    ("V", "volt", 1, VOLTAGE, "Mkmµ"),
    ("Ω", "ohm", 1, RESISTANCE, "MGkm"),
    ("F", "farad", 1, CAPACITANCE, "mµnp"),
    ("L", "litre liter", 1e-3, VOLUME, "dcmµ"),
    ("eV", "electronvolt", 1.602176634e-19, ENERGY, "GMk"),
    ("Wh", "", 3600, ENERGY, "GMk"),
    ("cal", "calorie", 4.184, ENERGY, "k"),
    ("bar", "", 1e5, PRESSURE, "m"),
    ("atm", "atmosphere", 101325, PRESSURE, ""),
    ("mmHg", "", 101325 / 760, PRESSURE, ""),
    ("psi", "", 6894.757293168, PRESSURE, ""),
    ("min", "minute", 60, TIME, ""),
    ("h", "hour hr", 3600, TIME, ""),
    ("", "day", 86400, TIME, ""),
    ("", "tonne", 1000, MASS, ""),
    ("lb", "pound", 0.45359237, MASS, ""),
    ("oz", "ounce", 0.028349523125, MASS, ""),
    ("ft", "foot feet", 0.3048, LENGTH, ""),
    ("", "inch", 0.0254, LENGTH, ""),
    ("yd", "yard", 0.9144, LENGTH, ""),
    ("mi", "mile", 1609.344, LENGTH, ""),
    ("mph", "", 0.44704, SPEED, ""),
    ("kph", "", 1 / 3.6, SPEED, ""),
    ("kmh", "", 1 / 3.6, SPEED, ""),
    ("hp", "horsepower", 745.69987158227, POWER, ""),
)
_PREFIXES = {
    "G": (1e9, "giga"), "M": (1e6, "mega"), "k": (1e3, "kilo"), "d": (1e-1, "deci"),
    "c": (1e-2, "centi"), "m": (1e-3, "milli"), "µ": (1e-6, "micro"), "n": (1e-9, "nano"),
    "p": (1e-12, "pico"),
}  # fmt: skip
# Lower case that people write for these, and that means nothing else.
_SLOPPY = {
    "n": "N", "kn": "kN", "j": "J", "kj": "kJ", "w": "W", "kw": "kW", "kwh": "kWh", "v": "V",
    "kv": "kV", "pa": "Pa", "kpa": "kPa", "hz": "Hz", "khz": "kHz", "mhz": "MHz", "ghz": "GHz",
    "l": "L", "ml": "mL", "dl": "dL", "cl": "cL", "KG": "kg", "Kg": "kg", "KM": "km",
    "Km": "km", "secs": "s", "mins": "min", "hrs": "h", "Kmh": "kmh",
}  # fmt: skip


def _build() -> tuple[dict[str, Unit], dict[str, Unit]]:
    symbols: dict[str, Unit] = {}
    words: dict[str, Unit] = {}
    for symbol, names, size, dimensions, prefixes in _TABLE:
        name = symbol or names.split()[0]
        if symbol:
            symbols[symbol] = Unit(symbol, size, dimensions)
        for word in names.split():
            for form in {word, word + "s", word + "es"}:
                words[form] = Unit(name, size, dimensions)
        for p in prefixes:
            scale, prefix = _PREFIXES[p]
            unit = Unit(p + symbol, scale * size, dimensions)
            symbols[p + symbol] = unit
            for word in names.split():
                words[prefix + word] = words[prefix + word + "s"] = unit
    for written, meant in _SLOPPY.items():
        symbols.setdefault(written, symbols[meant])
    for celsius in ("°C", "ºC"):
        symbols[celsius] = Unit("°C", 1.0, TEMPERATURE, ZERO_C)
    for fahrenheit in ("°F", "ºF"):
        symbols[fahrenheit] = Unit("°F", 5 / 9, TEMPERATURE, ZERO_C - 32 * 5 / 9)
    words["celsius"] = symbols["°C"]
    words["fahrenheit"] = symbols["°F"]
    return symbols, words


_SYMBOLS, _WORDS = _build()


# ---------------------------------------------------------------------------
# Reading a unit
# ---------------------------------------------------------------------------

_SUPERSCRIPTS = str.maketrans("⁰¹²³⁴⁵⁶⁷⁸⁹⁻⁺", "0123456789-+")
_TOKEN_RE = re.compile(
    r"degrees?\s+(?:C|F|[Cc]elsius|[Ff]ahrenheit)\b|[°º]\s?[CF](?![a-z])|[A-Za-zµΩ]+"
)
_POWER_RE = re.compile(r"\^\s*\(?([-−]?\d)\)?|([⁻]?[¹²³⁴])|(-?[1-4])(?![\d.])")
_POWER_WORD_RE = re.compile(r"\s+(squared|cubed)\b")
_BEFORE_WORD_RE = re.compile(r"(square|sq\.?|cubic)\s+(?=[a-z])")
_DIVIDE_RE = re.compile(r"\s*/\s*|\s+per\s+")
_TIMES_RE = re.compile(r"\s*[·⋅*]\s*|-(?=[A-Za-z])|\s(?=\S)|(?=[°º])")
# Units that may follow another after a space. "5 m in 2 s" isn't in metre-inches, and the
# next word is often "A", so the list is short.
_AFTER_SPACE = frozenset({"m", "s", "kg", "K", "°C", "N", "J", "mol"})


def tidy(text: str) -> str:
    """One spelling for characters that look the same, such as the two signs for micro."""
    return text.replace("μ", "µ").replace("\u2126", "Ω").replace("−", "-").replace("\u00a0", " ")


def _factor(text: str, pos: int) -> tuple[Unit, int, bool] | None:
    """One unit with its power, where it ends, and whether it is a symbol."""
    before = _BEFORE_WORD_RE.match(text, pos)
    start = before.end() if before else pos
    token = _TOKEN_RE.match(text, start)
    if token is None:
        return None
    word = re.sub(r"degrees?\s+|\s", "", token.group())
    if token.group().startswith("degree") and len(word) == 1:
        word = "°" + word
    unit = _SYMBOLS.get(word)
    symbol = unit is not None
    if unit is None:
        unit = _WORDS.get(word.lower())
    if unit is None:
        return None
    end, power = token.end(), 1
    if before:
        power = 3 if before.group(1) == "cubic" else 2
    elif m := _POWER_WORD_RE.match(text, end):
        power, end = (2 if m.group(1) == "squared" else 3), m.end()
    elif symbol and (m := _POWER_RE.match(text, end)):
        digits = (m.group(1) or m.group(2) or m.group(3)).translate(_SUPERSCRIPTS)
        power, end = int(digits.replace("−", "-")), m.end()
    if power != 1:
        shown = unit.text + str(power).translate(str.maketrans("0123456789-", "⁰¹²³⁴⁵⁶⁷⁸⁹⁻"))
        unit = Unit(shown, unit.factor**power, tuple(d * power for d in unit.dims))
    return unit, end, symbol


def read_unit(text: str, pos: int = 0) -> tuple[Unit, int] | None:
    """The unit that starts at ``pos`` and where it ends, or None.

    Reads ``km/h``, ``m/s^2``, ``kg m s⁻¹``, ``J/(kg K)``, ``metres per second squared``.
    Everything after a slash divides, as in ``J/kg K``.
    """
    first = _factor(text, pos)
    if first is None:
        return None
    unit, end, symbol = first
    shown, factor, powers, dividing = unit.text, unit.factor, list(unit.dims), False
    simple = True
    while True:
        divide = _DIVIDE_RE.match(text, end)
        separator = divide or _TIMES_RE.match(text, end)
        if separator is None:
            break
        start = separator.end()
        bracket = bool(divide) and text[start : start + 1] == "("
        if bracket:
            inside = read_unit(text, start + 1)
            if inside is None or text[inside[1] : inside[1] + 1] != ")":
                break
            following, stop, is_symbol = inside[0], inside[1] + 1, True
            label = f"({following.text})"
        else:
            found = _factor(text, start)
            if found is None:
                break
            following, stop, is_symbol = found
            label = following.text
        spaced = not divide and separator.group().isspace()
        if spaced and not (symbol and is_symbol and re.match(r"\S+", text[start:stop])):
            break
        if spaced and re.sub(r"[⁰¹²³⁴⁻]+$", "", label) not in _AFTER_SPACE:
            break
        dividing = dividing or bool(divide)
        sign = -1 if dividing else 1
        factor *= following.factor**sign
        powers = [a + sign * b for a, b in zip(powers, following.dims, strict=True)]
        shown += ("/" if divide else "·") + label
        end, simple = stop, False
    # °C/s means a change in temperature, so the offset only counts for °C alone.
    return Unit(shown, factor, tuple(powers), unit.offset if simple else 0.0), end


def parse_unit(text: str) -> Unit:
    """The unit that ``text`` spells, in full."""
    text = tidy(text).strip()
    found = read_unit(text)
    if found is None or text[found[1] :].strip(" ."):
        raise UnitError(f"I don't know the unit {text!r}")
    return found[0]
