"""Turns a question into what is given and what to find.

This decides whether the solver answers at all, so it prefers to give up: a question it
doesn't fully understand goes to the language model. It gives up when a number has no
unit, when a value could mean two things, and when the question mentions something the
formulas leave out, such as friction or a slope.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field

from stem_tutor.tools.physics.formulas import VARIABLES
from stem_tutor.tools.physics.units import (
    ACCELERATION,
    ENERGY,
    FORCE,
    LENGTH,
    SPEED,
    TEMPERATURE,
    TIME,
    Quantity,
    Unit,
    UnitError,
    read_unit,
    tidy,
)

GRAVITY = 9.81  # m/s²
LIGHT = 299_792_458.0  # m/s
WATER_HEAT = 4186.0  # J/(kg K)
WATER_DENSITY = 1000.0  # kg/m³


class NotUnderstood(ValueError):
    """The question isn't one these formulas can answer for certain."""


@dataclass(frozen=True)
class Given:
    variable: str
    value: Quantity
    text: str  # as written, "72 km/h"; empty if the question implies it


@dataclass
class Problem:
    find: str
    given: list[Given]
    about: frozenset[str] = frozenset()
    optional: frozenset[str] = frozenset()
    notes: list[str] = field(default_factory=list)
    unit: Unit | None = None  # the unit the answer was asked in

    @property
    def known(self) -> dict[str, Quantity]:
        return {g.variable: g.value for g in self.given}


# ---------------------------------------------------------------------------
# Numbers with units
# ---------------------------------------------------------------------------

_NUMBER_RE = re.compile(
    r"(?<![\w.^])(-?(?:\d{1,3}(?:,\d{3})+(?:\.\d+)?|\d+(?:\.\d+)?|\.\d+))"
    r"(?:\s*[x×*·]\s*10(?:\s*\^\s*\(?([-+]?\d+)\)?|([⁻⁺]?[⁰¹²³⁴⁵⁶⁷⁸⁹]+))|[eE]([-+]?\d+)(?![\w]))?"
)
_SUPERSCRIPTS = str.maketrans("⁰¹²³⁴⁵⁶⁷⁸⁹⁻⁺", "0123456789-+")
_LABEL_RE = re.compile(r"(?<![A-Za-z])(Δ?[A-Za-zλρ]|KE|PE|GPE)\s*(?:=|:|\bis\b|\bof\b)\s*$")


@dataclass(frozen=True)
class Measured:
    value: float
    unit: Unit
    start: int
    end: int
    label: str  # "v" in "v = 20 m/s"

    @property
    def quantity(self) -> Quantity:
        return self.unit.quantity(self.value)


def find_quantities(text: str) -> tuple[list[Measured], int]:
    """Every number with a unit, and how many numbers have none."""
    found: list[Measured] = []
    bare, end = 0, 0
    for m in _NUMBER_RE.finditer(text):
        if m.start() < end:  # the 2 of "m/s^2"
            continue
        exponent = m.group(2) or m.group(3) or m.group(4)
        value = float(m.group(1).replace(",", ""))
        if exponent:
            value *= 10.0 ** int(exponent.translate(_SUPERSCRIPTS))
        gap = re.compile(r"\s*-?(?=[A-Za-zµΩ°º])").match(text, m.end())
        unit = read_unit(text, gap.end()) if gap else None
        if unit is None or re.match(r"[A-Za-z]", text[unit[1] : unit[1] + 1]):
            bare += 1
            continue
        label = _LABEL_RE.search(text[: m.start()])
        end = unit[1]
        found.append(Measured(value, unit[0], m.start(), end, label.group(1) if label else ""))
    return found, bare


# ---------------------------------------------------------------------------
# What the question asks for
# ---------------------------------------------------------------------------

_ASK_RE = re.compile(
    r"\b(?:what(?:'s|\s+is|\s+are|\s+was|\s+will|\s+would)?|how|find|calculate|determine|"
    r"compute|work\s+out)\b|(?:^|[.?!]\s+)(?:give|state)\b",
    re.I,
)
# Phrases that name what to find; the first in the question wins, and the longest there.
_TARGETS: tuple[tuple[str, str], ...] = (
    (r"how\s+far|(?:total\s+)?(?:distance|displacement)|stopping\s+distance", "distance"),
    (r"how\s+(?:fast|quickly)|speed|velocity", "speed"),
    (r"(?:initial|starting|launch)\s+(?:speed|velocity)", "initial_speed"),
    (r"(?:final|impact|landing)\s+(?:speed|velocity)", "final_speed"),
    (r"(?:average|mean)\s+(?:speed|velocity)", "average_speed"),
    (r"how\s+long(?!\s+is\b)|how\s+much\s+time|how\s+many\s+(?:seconds|minutes|hours)|"
     r"(?:what|the)\s+time|time\s+(?:taken|needed|required|it\s+takes)|when", "time"),
    (r"acceleration|deceleration|retardation", "acceleration"),
    (r"how\s+(?:high|tall)|(?:maximum\s+|greatest\s+)?height", "height"),
    (r"how\s+deep|depth", "depth"),
    (r"radius", "radius"),
    (r"extension|how\s+(?:far|much)\s+(?:does|will|is)\s+(?:the|a)\s+spring\s+"
     r"(?:stretch|extend|compress)\w*", "extension"),
    (r"wave\s*length", "wavelength"),
    (r"frequency", "frequency"),
    (r"(?:time\s+)?period", "period"),
    (r"mass", "mass"),
    (r"weight|how\s+much\s+does\b[^.?]*?\bweigh", "weight"),
    (r"(?:resultant\s+|net\s+|unbalanced\s+|average\s+|braking\s+|centripetal\s+)?force|"
     r"how\s+hard", "force"),
    (r"momentum", "momentum"),
    (r"impulse|change\s+in\s+momentum", "impulse"),
    (r"moment|torque|turning\s+effect", "moment"),
    (r"(?:how\s+much\s+)?work(?!\s+out)(?:\s+done)?", "work"),
    (r"(?:how\s+much\s+)?(?:(?:electrical|thermal|total|stored)\s+)?energy(?:\s+stored)?",
     "energy"),
    (r"(?:how\s+much\s+)?kinetic\s+energy|\bKE\b", "kinetic_energy"),
    (r"(?:how\s+much\s+)?(?:gravitational\s+)?potential\s+energy|\bG?PE\b", "potential_energy"),
    (r"(?:how\s+much\s+)?elastic\s+(?:potential\s+)?energy", "elastic_energy"),
    (r"(?:how\s+much\s+)?heat(?:\s+energy)?", "heat"),
    (r"power|how\s+many\s+watts", "power"),
    (r"(?:spring|force)\s+constant|stiffness", "spring_constant"),
    (r"density", "density"),
    (r"volume", "volume"),
    (r"(?:surface\s+|contact\s+)?area", "area"),
    (r"pressure", "pressure"),
    (r"voltage|potential\s+difference|p\.?d\.?\b|emf|how\s+many\s+volts", "voltage"),
    (r"current|how\s+many\s+amp(?:ere)?s", "current"),
    (r"resistance", "resistance"),
    (r"charge", "charge"),
    (r"capacitance", "capacitance"),
    (r"specific\s+heat(?:\s+capacity)?", "specific_heat"),
    (r"(?:temperature\s+(?:change|rise|increase)|(?:change|rise|increase)\s+in\s+temperature)",
     "temperature_change"),
)  # fmt: skip
_TARGET_RES = tuple((re.compile(rf"\b(?:{p})\b", re.I), v) for p, v in _TARGETS)

# "find v", "t = ?"
_LETTERS = {
    "u": "initial_speed", "v": "speed", "a": "acceleration", "t": "time", "s": "distance",
    "d": "distance", "h": "height", "m": "mass", "F": "force", "I": "current", "R": "resistance",
    "f": "frequency", "λ": "wavelength", "ρ": "density", "x": "extension", "k": "spring_constant",
    "P": "power", "V": "voltage", "Q": "charge", "KE": "kinetic_energy",
    "PE": "potential_energy", "GPE": "potential_energy",
}  # fmt: skip
_FIND_LETTER_RE = re.compile(
    r"\b(?i:find|calculate|determine|what\s+is|what's|solve\s+for)\s+(KE|GPE|PE|[A-Za-zλρ])\b(?!')"
    r"|(?<![A-Za-z])([A-Za-zλρ])\s*=\s*\?"
)

_ALSO_RE = re.compile(r"\s*(?:,|,?\s*and|or)\s+(?:also\s+)?(?:(?:what|find)\s+)?(?:the\s+|its\s+)?")


def _find_target(text: str) -> tuple[str, int]:
    """What to find, and where the question says so."""
    asks = list(_ASK_RE.finditer(text))
    if not asks:
        raise NotUnderstood
    letter = _FIND_LETTER_RE.search(text)
    if letter:
        name = letter.group(1) or letter.group(2)
        if name in _LETTERS:
            return _LETTERS[name], letter.start()
    # The last question word that has something to find after it: "A car travels at…, what…"
    for ask in reversed(asks):
        stop = re.compile(r"[.?!;](?:\s|$)").search(text, ask.start())
        clause_end = stop.start() if stop else len(text)
        hits = []
        for pattern, variable in _TARGET_RES:
            m = pattern.search(text, ask.start(), clause_end)
            if m:
                hits.append((m.start(), -m.end(), variable))
        if hits:
            hits.sort()
            start, end, variable = hits[0]
            # "Find the acceleration and the distance": two answers are wanted.
            also = _ALSO_RE.match(text, -end, clause_end)
            if also and any(p.match(text, also.end(), clause_end) for p, _ in _TARGET_RES):
                raise NotUnderstood
            return variable, start
    raise NotUnderstood


# ---------------------------------------------------------------------------
# What the question is about
# ---------------------------------------------------------------------------

# Things the formulas leave out. Saying they don't matter is fine.
_IGNORED_RE = re.compile(
    r"\b(?:ignor\w+|neglect\w*|no|without|negligible|assum\w+\s+no)\s+(?:any\s+|the\s+)?"
    r"(?:effects?\s+of\s+)?(?:air\s+resistance|friction|drag|heat\s+loss(?:es)?|energy\s+loss(?:es)?)"
    r"(?:\s+(?:and|or)\s+(?:air\s+resistance|friction|drag))?|\bfriction\s*less\b"
    r"|\b(?:air\s+resistance|friction|drag)\s+(?:is|can\s+be)\s+(?:negligible|ignored|neglected)",
    re.I,
)
_TOO_HARD_RE = re.compile(
    r"\b(?:friction\w*|drag|air\s+resistance|resistive|incline\w*|slopes?|ramps?|uphill|downhill|"
    r"angles?|horizontal\s+and\s+vertical|projectile\w*|horizontally|diagonal\w*|pulleys?|"
    r"tension|ropes?|collid\w+|collisions?|recoils?|explo\w+|rebounds?|bounces?|relative|"
    r"pendulums?|orbit\w*|satellites?|planets?|buoyan\w*|upthrust|float\w*|sinks?|"
    r"efficien\w+|percent\w*|lost|wasted?|loses|losses|transformer\w*|turns|"
    r"internal\s+resistance|series|parallel|resistors|bulbs|lamps|cells|batteries|"
    r"diameter|circumference|melt\w*|boil\w*|freez\w*|evaporat\w*|latent|steam|ice|"
    r"refract\w*|lens\w*|mirrors?|photons?|electrons?|protons?|neutrons?|nucle\w+|half-?life|"
    r"decay\w*|two|three|four|both|each|another|other|together|combined|respectively|"
    r"twice|double[sd]?|half|halve[sd]?|triple[sd]?|times\s+(?:as|the)|ratio|per\s*cent|"
    r"more\s+than|less\s+than|then\s+(?:\w+\s+){0,3}(?:stops?|slows?|brakes?|accelerates?|"
    r"decelerates?|travels?|moves?|continues?)|returns?|(?:falls?|comes?)\s+back|round\s+trip|echo\w*|"
    r"in\s+the\s+air|reaction\s+time|thinking|prove|derive|show\s+that|graph|sketch|"
    r"terminal|escape|relativ\w+|spin\w*|rotat\w*|angular|rpm|revolutions?|tyres?|wheels?)\b|%|°(?!\s?[CF])"
    r"|\b\d+\s*degrees?\b(?!\s*(?:C|F|celsius|fahrenheit)\b)",
    re.I,
)

_SPEEDING_RE = re.compile(
    r"\b(?:accelerat\w+|decelerat\w+|retard\w+|speeds?\s+up|slow(?:s|ed|ing)?\s+down|brak\w+|"
    r"from\s+rest|at\s+rest|to\s+rest|(?:to\s+a\s+)?stop(?:s|ped|ping)?|stationary|"
    r"(?:initial|final)\s+(?:speed|velocity)|reach(?:es|ed)?\s+(?:a\s+)?"
    r"(?:(?:speed|velocity)\s+of\s+)?[\d.]+\s*(?:m/s|k?mp?h|km))\b",
    re.I,
)
_FROM_REST_RE = re.compile(
    r"\b(?:from\s+(?:rest|a\s+standstill)|(?:initially|starts?|starting|is|was)\s+(?:at\s+rest|"
    r"stationary)|stationary|at\s+rest)\b", re.I
)  # fmt: skip
_TO_REST_RE = re.compile(
    r"\b(?:(?:comes?|came|coming|brought|bring|brings)\s+(?:\w+\s+){0,3}?to\s+(?:rest|a\s+"
    r"(?:complete\s+)?(?:stop|halt))|to\s+(?:a\s+)?(?:stop|rest|halt)|stop(?:s|ped|ping)?)\b", re.I
)  # fmt: skip
_SLOWING_RE = re.compile(r"\b(?:decelerat\w+|retard\w+|slow\w*|brak\w+)\b", re.I)
_FALLING_RE = re.compile(
    r"\b(?:free[-\s]?fall\w*|falls?|fell|falling|drops?|dropped|dropping|released)\b", re.I
)
_UPWARD_RE = re.compile(
    r"\b(?:thrown?|throws?|tossed|launched|fired|shot|kicked|projected|jumps?)\b[^.?]*?"
    r"\b(?:up|upwards?|vertically|into\s+the\s+air)\b", re.I
)  # fmt: skip
_DOWNWARD_RE = re.compile(r"\b(?:thrown?|throws?|tossed)\b[^.?]*?\bdown(?:wards?)?\b", re.I)
_TOP_RE = re.compile(r"\b(?:maximum|max|highest|greatest|peak|top|how\s+high)\b", re.I)
_LIFT_RE = re.compile(
    r"\b(?:lift\w*|rais\w+|climb\w*|hoist\w*|above|height|high|up\s+(?:a|the)\s+(?:stairs?|"
    r"flight|ladder|wall|cliff|building|hill|mountain))\b", re.I
)  # fmt: skip
_UP_RE = re.compile(r"\b(?:up|upwards?|vertical\w*|rockets?|elevators?|cranes?|lift-?off)\b", re.I)
_WELL_RE = re.compile(r"\bdeep\s+is\s+the\s+(?:well|hole|shaft|mine|pit)\b", re.I)
_TURNING_RE = re.compile(r"\b(?:moments?|torques?|pivot\w*|spanner|wrench|hinge\w*|lever)\b", re.I)
_CIRCLE_RE = re.compile(r"\b(?:circle|circular|centripetal|radius|bend|roundabout)\b", re.I)
_LIGHT_RE = re.compile(
    r"\b(?:light|radio|electromagnetic|em\s+waves?|microwaves?|x-?rays?|infrared|ultraviolet|"
    r"gamma|wi-?fi|laser)\b", re.I
)  # fmt: skip
_MOON_RE = re.compile(r"\b(?:moon|mars|jupiter|venus|saturn|mercury|neptune|uranus|space)\b", re.I)
_SPRING_RE = re.compile(r"\b(?:springs?|elastic|stretch\w*|compress\w*)\b", re.I)


def _near(text: str, item: Measured, items: list[Measured]) -> tuple[str, str]:
    """The words before and after a quantity, up to its neighbours or the sentence's end."""
    index = items.index(item)
    left = items[index - 1].end if index else 0
    right = items[index + 1].start if index + 1 < len(items) else len(text)
    before = re.split(r"[.?!;](?:\s|$)", text[left : item.start])[-1]
    after = re.split(r"[.?!;,](?:\s|$)", text[item.end : right])[0]
    return before, after


# (words before, words after) that settle what a length, time, energy… is.
_LENGTH_WORDS: tuple[tuple[str, str], ...] = (
    (r"wave\s*length", "wavelength"),
    (r"radius", "radius"),
    (r"extension|extend\w*|stretch\w*|compress\w*", "extension"),
    (r"depth|deep|below\s+the\s+surface|underwater", "depth"),
    (r"height|high|tall|rais\w+|lift\w*|above|climb\w*|hoist\w*|drop\w*|fall\w*|fell|cliff|tower|"
     r"building|bridge|up", "height"),
)  # fmt: skip


def _length(before: str, after: str) -> str:
    # The words right around it count first: "stretches 0.1 m", "10 m high".
    for words in (after[:14], before[-26:], before, after):
        for pattern, variable in _LENGTH_WORDS:
            if re.search(rf"\b(?:{pattern})\b", words, re.I):
                return variable
    return "distance"


def _energy(before: str, after: str, text: str) -> str:
    near = f"{before} {after}"
    for pattern, variable in (
        (r"kinetic|\bKE\b", "kinetic_energy"),
        (r"elastic", "elastic_energy"),
        (r"potential|\bG?PE\b", "potential_energy"),
        (r"\bwork\b", "work"),
    ):
        if re.search(pattern, near, re.I):
            return variable
    if re.search(r"\bspecific\s+heat|\bheat|\btemperature|\bwarm", text, re.I):
        return "heat"
    return "elastic_energy" if _SPRING_RE.search(text) else "energy"


_BY_DIMENSION = {
    v.dims: name
    for name, v in reversed(VARIABLES.items())
    if v.dims not in (LENGTH, ENERGY, SPEED, FORCE, TIME, ACCELERATION, TEMPERATURE)
}
# Letters that say which of several variables with the same unit is meant.
_LABELS = {
    "u": ("initial_speed",), "v": ("final_speed", "speed"), "s": ("distance",),
    "d": ("distance",), "h": ("height",), "r": ("radius",), "x": ("extension",),
    "λ": ("wavelength",), "T": ("period",), "t": ("time",), "g": ("gravity",),
    "a": ("acceleration",), "W": ("work", "weight"), "F": ("force",), "KE": ("kinetic_energy",),
    "PE": ("potential_energy",), "GPE": ("potential_energy",), "Q": ("heat",), "p": ("momentum",),
}  # fmt: skip


class _Reader:
    def __init__(self, question: str) -> None:
        text = re.sub(r"\s+", " ", tidy(question)).strip()
        # "from 0 to 100 km/h" and "from 30 m/s to 0" share one unit.
        text = re.sub(r"\bfrom (0|zero) to (?=\d)", "from rest to ", text, flags=re.I)
        self.text = re.sub(r"(?<=/s|/h|ph) to (0|zero)\b(?![.\d]*\s?[a-z]+/)", " to rest", text)
        self.plain = _IGNORED_RE.sub(" ", self.text)
        self.items, self.bare = find_quantities(self.text)
        self.given: dict[str, Given] = {}
        self.notes: list[str] = []
        self.optional: set[str] = set()

    def has(self, pattern: re.Pattern[str]) -> bool:
        return pattern.search(self.plain) is not None

    def put(self, variable: str, value: Quantity, text: str = "") -> None:
        if variable in self.given:
            raise NotUnderstood  # two values for one thing
        self.given[variable] = Given(variable, value, text)

    def assume(self, variable: str, value: float, note: str) -> None:
        if variable not in self.given:
            self.put(variable, Quantity(value, VARIABLES[variable].dims))
            self.optional.add(variable)
            self.notes.append(note)

    def read(self) -> Problem:
        find, where = _find_target(self.text)
        self._answer_unit(where)
        if self.bare or not self.items or _TOO_HARD_RE.search(self.plain):
            raise NotUnderstood
        upward, downward = self.has(_UPWARD_RE), self.has(_DOWNWARD_RE)
        falling = self.has(_FALLING_RE) and not self.has(re.compile(r"\btemperature\b", re.I))
        vertical = upward or downward or falling
        labels = {i.label for i in self.items}
        motion = vertical or self.has(_SPEEDING_RE) or "u" in labels or find == "initial_speed"
        accelerations = [i for i in self.items if i.unit.dims == ACCELERATION]
        speeds = [i for i in self.items if i.unit.dims == SPEED]
        timed = any(i.unit.dims == TIME for i in self.items)
        circle = self.has(_CIRCLE_RE) and not vertical and len(speeds) <= 1 and not timed
        motion = motion and not circle
        if (accelerations or len(speeds) > 1 or find == "acceleration") and speeds and not circle:
            motion = True
        self.motion, self.vertical = motion, vertical

        self._temperatures()
        for item in self.items:
            if item.unit.dims != TEMPERATURE and item.unit.dims != SPEED:
                self._place(item, find)
        self._place_speeds(speeds, upward=upward, find=find)

        # Lifting something means working against its weight too.
        up = upward or self.has(_LIFT_RE) or self.has(_UP_RE)
        if up and "force" in self.given and (motion or find == "acceleration"):
            raise NotUnderstood

        about = {"motion" if motion else "steady"}
        if self.has(_TURNING_RE):
            about.add("turning")
        if circle:
            about.add("circle")
        if "charge" in self.given or find == "charge":
            about.add("charge")

        if "weight" in self.given and ("area" in self.given or find == "area"):
            weight = self.given.pop("weight")  # what stands on the area is its weight
            self.put("force", weight.value, weight.text)
        find = self._settle_target(find, motion, vertical, about)
        if motion:
            self._implied(find, upward, downward, falling)
        self._constants(find, vertical)
        return Problem(
            find,
            list(self.given.values()),
            frozenset(about),
            frozenset(self.optional),
            self.notes,
            self.unit,
        )

    # -- the unit asked for ---------------------------------------------------
    def _answer_unit(self, where: int) -> None:
        """ "What is its speed in km/h?" """
        self.unit: Unit | None = None
        for m in re.finditer(r"\bin\s+(?=[A-Za-zµΩ°])", self.text[where:]):
            found = read_unit(self.text, where + m.end())
            if found and re.match(r"\s*(?:[?.,;]|$|if\b|when\b|of\b)", self.text[found[1] :]):
                self.unit = found[0]
                return

    # -- placing values -------------------------------------------------------
    def _temperatures(self) -> None:
        items = [i for i in self.items if i.unit.dims == TEMPERATURE]
        if not items:
            return
        if len(items) == 2:
            between = self.text[items[0].end : items[1].start]
            if not re.fullmatch(r"\s*(?:to|until\s+it\s+(?:is|reaches))\s*", between):
                raise NotUnderstood
            change = items[1].quantity - items[0].quantity
            written = self.text[items[0].start : items[1].end]
        elif len(items) == 1:
            before, after = _near(self.text, items[0], self.items)
            words = f"{before[-40:]} {after[:20]}"
            if not re.search(r"\b(?:by|rise|rises|change|increase|warmer|hotter)\b", words, re.I):
                raise NotUnderstood
            change = items[0].unit.difference(items[0].value)
            written = self.text[items[0].start : items[0].end]
        else:
            raise NotUnderstood
        if change.value < 0:  # cooling gives out as much heat as warming takes in
            change = -change
        self.put("temperature_change", change, written)

    def _place(self, item: Measured, find: str) -> None:
        dimension = item.unit.dims
        before, after = _near(self.text, item, self.items)
        written = self.text[item.start : item.end]
        for name in _LABELS.get(item.label, ()):
            if VARIABLES[name].dims == dimension:
                self.put(self._length_role(name, find), item.quantity, written)
                return
        if dimension == LENGTH:
            variable = self._length_role(_length(before, after), find)
        elif dimension == TIME:
            is_period = re.search(r"\bperiod\b", before[-30:], re.I)
            variable = "period" if is_period else "time"
        elif dimension == ACCELERATION:
            gravity = re.search(r"\bgravit\w+|\bfree[-\s]fall|\bg\b", f"{before} {after}")
            variable = "gravity" if gravity else "acceleration"
        elif dimension == FORCE:
            variable = "weight" if re.search(r"\bweigh\w*", f"{before[-30:]} {after}", re.I) else (
                "force")  # fmt: skip
        elif dimension == ENERGY:
            newton_metres = "N" in item.unit.text
            variable = "moment" if newton_metres else _energy(before, after, self.text)
        elif dimension == VARIABLES["momentum"].dims:
            impulse = re.search(r"\bimpulse|\bchange\b", before, re.I) or "N" in item.unit.text
            variable = "impulse" if impulse else "momentum"
        elif dimension in _BY_DIMENSION:
            variable = _BY_DIMENSION[dimension]
        else:
            raise NotUnderstood
        self.put(variable, item.quantity, written)

    def _length_role(self, name: str, find: str) -> str:
        """The height something falls from is the distance it moves."""
        has_force = any(i.unit.dims == FORCE for i in self.items)
        if name == "distance" and not has_force and not self.motion and self.has(_LIFT_RE):
            name = "height"  # "lifting a 10 kg box 2 m"
        if name != "height":
            return name
        if self.vertical or (has_force and not re.search(r"\bweigh", self.text, re.I)):
            return "distance"
        return "height" if find != "speed" or not self.motion else "distance"

    def _place_speeds(self, speeds: list[Measured], *, upward: bool, find: str) -> None:
        if not self.motion:
            for item in speeds:
                self.put("speed", item.quantity, self.text[item.start : item.end])
            return
        roles: list[str | None] = []
        for item in speeds:
            before, after = _near(self.text, item, self.items)
            close = before[-32:]
            role = {"u": "initial_speed", "v": "final_speed"}.get(item.label)
            if role is None and re.search(r"\bfinal\b|\breach\w*\b|\bhits?\b", close):
                role = "final_speed"
            if role is None and re.search(r"\bto\s*(?:a\s+(?:speed|velocity)\s+of\s*)?$", close):
                role = "final_speed"
            if role is None and re.search(r"\binitial\w*\b|\bfrom\b|\bstart\w*\b", close):
                role = "initial_speed"
            if role is None and re.match(r"\s*(?:when|as)\s+it\s+(?:hits|lands)", after):
                role = "final_speed"
            roles.append(role)
        starts_known = self.has(_FROM_REST_RE) or (
            self.has(_FALLING_RE) and not upward and not self.has(_DOWNWARD_RE)
        )
        for i, role in enumerate(roles):
            if role is None:
                others = {r for j, r in enumerate(roles) if j != i}
                if starts_known or "initial_speed" in others or find == "initial_speed":
                    roles[i] = "final_speed"
                else:  # "a car at 20 m/s brakes…"
                    roles[i] = "initial_speed"
        for item, role in zip(speeds, roles, strict=True):
            assert role is not None
            self.put(role, item.quantity, self.text[item.start : item.end])

    # -- what the words imply -------------------------------------------------
    def _settle_target(self, find: str, motion: bool, vertical: bool, about: set[str]) -> str:
        if find == "average_speed":
            about.add("steady")
            if motion and any(g.endswith("_speed") for g in self.given):
                raise NotUnderstood
            about.discard("motion")
            return "speed"
        if motion and find == "speed" and self._to_reach_top():
            return "initial_speed"
        if motion and find == "speed":
            if "final_speed" in self.given and "initial_speed" not in self.given:
                return "initial_speed"
            return "final_speed"
        if find == "final_speed" and not motion:
            return "speed"
        if find == "height" and motion:  # how far it rose or fell
            return "distance"
        if find == "depth" and motion:
            if not self.has(_WELL_RE):
                raise NotUnderstood
            return "distance"
        lifting = self.has(_LIFT_RE)
        if find == "extension" or (find == "distance" and "spring_constant" in self.given):
            return "extension"
        if find == "distance" and ("potential_energy" in self.given):
            return "height"
        if find in ("work", "energy") and lifting and "force" not in self.given and (
            "height" in self.given and "mass" in self.given
        ):  # fmt: skip
            return "potential_energy"
        if find == "energy":
            if "temperature_change" in self.given:
                return "heat"
            if "extension" in self.given:
                return "elastic_energy"
        return find

    def _to_reach_top(self) -> bool:
        """ "With what speed must it be thrown up to reach 20 m?" """
        speeds = {"initial_speed", "final_speed"} & self.given.keys()
        return not speeds and "time" not in self.given and self.has(_UPWARD_RE) and self.has(
            re.compile(r"\bto\s+reach\b|\breaches\b", re.I)
        )  # fmt: skip

    def _implied(self, find: str, upward: bool, downward: bool, falling: bool) -> None:
        stops = self.has(_TO_REST_RE) or (
            upward
            and "time" not in self.given
            and (self.has(_TOP_RE) or (find == "initial_speed" and "distance" in self.given))
        ) or (upward and find == "time" and self.has(_TOP_RE))  # fmt: skip
        rests = self.has(_FROM_REST_RE) or (falling and not upward and not downward)
        if self.has(re.compile(r"\bto\s+rest\b", re.I)) and not self.has(
            re.compile(r"\bfrom\s+rest\b", re.I)
        ):
            rests = rests and falling
        if rests and "initial_speed" not in self.given and find != "initial_speed":
            self.put("initial_speed", Quantity(0.0, SPEED))
            self.notes.append("It starts from rest, so u = 0.")
        if stops and not rests and "final_speed" not in self.given and find != "final_speed":
            self.put("final_speed", Quantity(0.0, SPEED))
            self.notes.append(
                "At the highest point it stops for a moment, so v = 0."
                if upward
                else "It stops, so v = 0."
            )
        if upward or downward or falling:
            if "acceleration" in self.given or "force" in self.given:
                raise NotUnderstood
            g = self.given.pop("gravity", None)
            if g is None and self.has(_MOON_RE):
                raise NotUnderstood
            size = g.value.value if g else GRAVITY
            self.put("acceleration", Quantity(-size if upward else size, ACCELERATION))
            if upward:
                self.notes.append(f"Up is positive, so gravity makes a = −{size:g} m/s².")
            else:
                self.notes.append(f"Gravity gives a = g = {size:g} m/s².")
            self.notes.append("Air resistance is ignored.")
            if find in ("final_speed", "initial_speed", "time", "distance"):
                self.optional.add("mass")  # everything falls equally fast
        speeds = (self.given.get("initial_speed"), self.given.get("final_speed"))
        slower = all(speeds) and speeds[0].value.value > speeds[1].value.value  # type: ignore[union-attr]
        if not (upward or downward or falling) and (slower or self.has(_SLOWING_RE)):
            for name in ("acceleration", "force"):
                if name in self.given and self.given[name].value.value > 0:
                    old = self.given[name]
                    self.given[name] = Given(name, -old.value, "")
                    self.notes.append(
                        f"It slows down, so the {name} is negative: it points against the motion."
                    )

    def _constants(self, find: str, vertical: bool) -> None:
        names = set(self.given) | {find}
        pressure = "depth" in names and names & {"pressure", "density"}
        if ({"weight", "potential_energy", "height"} & names or pressure) and not vertical:
            if self.has(_MOON_RE) and "gravity" not in self.given:
                raise NotUnderstood
            self.assume("gravity", GRAVITY, f"I used g = {GRAVITY} m/s².")
        elif "gravity" in self.given:
            raise NotUnderstood
        travels = {"distance", "time"} <= names and len(names) == 2
        if ("wavelength" in names or travels) and "speed" not in names and self.has(_LIGHT_RE):
            self.assume("speed", LIGHT, "I used the speed of light, c = 2.998 × 10⁸ m/s.")
        water = self.has(re.compile(r"\bwater\b", re.I))
        if water and "temperature_change" in names and find != "specific_heat":
            self.assume(
                "specific_heat", WATER_HEAT,
                f"I used {WATER_HEAT:g} J/(kg·K) for the specific heat capacity of water.",
            )  # fmt: skip
        if pressure and water and find != "density":
            self.assume("density", WATER_DENSITY, "I used 1000 kg/m³ for the density of water.")


def read_problem(question: str) -> Problem:
    """What is given and what to find. Raises :class:`NotUnderstood` when unsure."""
    try:
        return _Reader(question).read()
    except UnitError:
        raise NotUnderstood from None
