from __future__ import annotations

import pytest

from stem_tutor.tools.elements import ATOMIC_MASS
from stem_tutor.tools.formula import FormulaError, extract_formula, molar_mass, parse_formula


def test_periodic_table_is_complete() -> None:
    assert len(ATOMIC_MASS) == 118


@pytest.mark.parametrize(
    ("formula", "expected"),
    [
        ("H2O", {"H": 2, "O": 1}),
        ("NaCl", {"Na": 1, "Cl": 1}),
        ("Ca(OH)2", {"Ca": 1, "O": 2, "H": 2}),
        ("Al2(SO4)3", {"Al": 2, "S": 3, "O": 12}),
        ("K4[Fe(CN)6]", {"K": 4, "Fe": 1, "C": 6, "N": 6}),
        ("CuSO4·5H2O", {"Cu": 1, "S": 1, "O": 9, "H": 10}),
        ("CuSO4.5H2O", {"Cu": 1, "S": 1, "O": 9, "H": 10}),
        ("C6H12O6", {"C": 6, "H": 12, "O": 6}),
    ],
)
def test_parse_formula(formula: str, expected: dict[str, int]) -> None:
    assert dict(parse_formula(formula)) == expected


@pytest.mark.parametrize(
    ("formula", "expected"),
    [
        ("H2O", 18.015),
        ("NaCl", 58.440),
        ("Ca(OH)2", 74.092),
        ("H2SO4", 98.072),
        ("C6H12O6", 180.156),
        ("CuSO4·5H2O", 249.677),
    ],
)
def test_molar_mass(formula: str, expected: float) -> None:
    assert molar_mass(formula) == pytest.approx(expected, abs=1e-3)


@pytest.mark.parametrize(
    "bad",
    [
        "",
        "Can",  # the old parser silently read this as calcium
        "Xx2",  # unknown element
        "Ca(OH2",  # unclosed bracket
        "CaOH)2",  # unmatched close
        "Ca(OH]2",  # mismatched bracket types
        "2",  # number with no element
        "H0",  # zero count
        "CuSO4·",  # dangling hydrate separator
        "h2o",  # lowercase
    ],
)
def test_invalid_formulas_raise(bad: str) -> None:
    with pytest.raises(FormulaError):
        parse_formula(bad)


@pytest.mark.parametrize(
    ("question", "expected"),
    [
        ("What is the molar mass of H2SO4?", "H2SO4"),
        ("molar mass of Ca(OH)2", "Ca(OH)2"),
        ("What is the molar mass of NaCl?", "NaCl"),
        ("Can I get the molar mass of NaCl please", "NaCl"),
        ("In water, what is the molar mass of KBr?", "KBr"),
        ("What is the molar mass of water?", "H2O"),
        ("molar mass of table salt", "NaCl"),
        ("What is the molar mass of He", "He"),
        ("molar mass of CuSO4·5H2O.", "CuSO4·5H2O"),
        ("what is the molar mass", None),
    ],
)
def test_extract_formula(question: str, expected: str | None) -> None:
    assert extract_formula(question) == expected
