"""Reading numbers the way students write them: 1.8e-5, 1.8 x 10^-5, 1.8×10⁻⁵."""

from __future__ import annotations

import re

_SUPERSCRIPTS = str.maketrans("⁰¹²³⁴⁵⁶⁷⁸⁹⁻⁺", "0123456789-+")

# A signed decimal, optionally in scientific notation. Group 1 is the whole number.
NUMBER = (
    r"([-−]?(?:\d+(?:[.,]\d+)?|[.,]\d+)"
    r"(?:\s*[x×*·]\s*10\s*\^?\s*[-−⁻+⁺]?\s*[\d⁰¹²³⁴⁵⁶⁷⁸⁹]+|[eE][-+]?\d+)?)"
)

_SCI_RE = re.compile(r"^(.+?)\s*[x×*·]\s*10\s*\^?\s*(.+)$")


def to_float(text: str) -> float:
    """Convert a match of :data:`NUMBER` to a float."""
    t = text.strip().replace("−", "-").replace(",", ".")
    m = _SCI_RE.match(t)
    if m:
        mantissa, exponent = m.group(1), m.group(2).translate(_SUPERSCRIPTS).replace(" ", "")
        return float(mantissa) * 10.0 ** int(exponent)
    return float(t)
