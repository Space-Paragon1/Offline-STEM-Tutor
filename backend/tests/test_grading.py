from __future__ import annotations

import pytest

from stem_tutor.learning.grading import grade, parse_quantity
from stem_tutor.learning.models import MultipleChoice, Numeric, RubricItem, ShortAnswer


@pytest.mark.parametrize(
    ("text", "value", "unit"),
    [
        ("18.015", 18.015, ""),
        ("18.02 g/mol", 18.02, "g/mol"),
        ("≈ 0.25 M", 0.25, "M"),
        ("2.5 x 10^-3 mol/L", 2.5e-3, "mol/L"),
        ("2.5×10⁻³ mol/L", 2.5e-3, "mol/L"),
        ("3.011e23", 3.011e23, ""),
        ("1,234.5 g", 1234.5, "g"),
        ("0,75", 0.75, ""),
        ("−2", -2.0, ""),
        ("pH = 11", 11.0, ""),
    ],
)
def test_parse_quantity(text: str, value: float, unit: str) -> None:
    parsed = parse_quantity(text)
    assert parsed is not None
    assert parsed[0] == pytest.approx(value)
    assert parsed[1] == unit


def test_parse_quantity_without_a_number() -> None:
    assert parse_quantity("I don't know") is None


MOLARITY = Numeric(id="q", skill="s", prompt="?", answer=0.18, unit="mol/L", tolerance=0.02)


class TestNumeric:
    @pytest.mark.parametrize("answer", ["0.18", "0.181 mol/L", "0.18 M", "180 mM", "180 mmol/L"])
    def test_accepts_equivalent_answers(self, answer: str) -> None:
        assert grade(MOLARITY, answer).correct

    def test_rejects_wrong_value(self) -> None:
        result = grade(MOLARITY, "0.36")
        assert not result.correct
        assert result.expected == "0.18 mol/L"

    def test_close_answer_gets_a_hint(self) -> None:
        result = grade(MOLARITY, "0.19")
        assert not result.correct
        assert "Close" in result.feedback

    def test_wrong_kind_of_unit(self) -> None:
        result = grade(MOLARITY, "0.18 g")
        assert not result.correct
        assert "units" in result.feedback

    def test_unknown_unit_words_are_ignored(self) -> None:
        assert grade(MOLARITY, "0.18 roughly").correct

    def test_no_number(self) -> None:
        assert "couldn't find a number" in grade(MOLARITY, "no idea").feedback

    def test_absolute_tolerance_for_ph(self) -> None:
        ph = Numeric(id="q", skill="s", prompt="?", answer=2.0, tolerance=0, abs_tolerance=0.05)
        assert grade(ph, "2.04").correct
        assert not grade(ph, "2.1").correct

    def test_exact_integer_answer(self) -> None:
        calls = Numeric(id="q", skill="s", prompt="?", answer=6, tolerance=0)
        assert grade(calls, "6").correct
        assert not grade(calls, "5").correct


CHOICE = MultipleChoice(id="q", skill="s", prompt="?", options=["Stack", "Queue", "Heap"], answer=1)


class TestMultipleChoice:
    @pytest.mark.parametrize("answer", ["1", "b", "B", "Queue", " queue "])
    def test_accepts_index_letter_or_text(self, answer: str) -> None:
        assert grade(CHOICE, answer).correct

    def test_wrong_option(self) -> None:
        result = grade(CHOICE, "0")
        assert not result.correct
        assert result.expected == "Queue"

    def test_out_of_range(self) -> None:
        assert grade(CHOICE, "7").feedback == "Pick one of the options."


ACIDITY = ShortAnswer(
    id="q",
    skill="s",
    prompt="Why is phenol more acidic than ethanol?",
    rubric=[
        RubricItem(any_of=["phenoxide", "conjugate base"], feedback="Name the phenoxide ion."),
        RubricItem(any_of=["resonan", "delocali"], feedback="Mention resonance."),
        RubricItem(any_of=["stabili", "stable"], feedback="Say it is stabilised."),
    ],
    pass_score=0.6,
    sample_answer="…",
)


class TestShortAnswer:
    def test_full_marks(self) -> None:
        result = grade(
            ACIDITY,
            "The phenoxide ion is stabilized because its charge is delocalised by resonance.",
        )
        assert result.correct
        assert result.score == 1
        assert result.missing == []

    def test_synonyms_and_spelling_variants_count(self) -> None:
        result = grade(ACIDITY, "Its conjugate base is stabilised by resonance")
        assert result.correct
        assert result.score == 1

    def test_two_of_three(self) -> None:
        result = grade(ACIDITY, "Resonance makes the anion more stable.")
        assert result.correct
        assert result.score == pytest.approx(2 / 3, abs=1e-3)
        assert result.missing == ["Name the phenoxide ion."]
        assert "Name the phenoxide ion." in result.feedback

    def test_fails_below_pass_score(self) -> None:
        result = grade(ACIDITY, "Because of the benzene.")
        assert not result.correct
        assert len(result.missing) == 3

    def test_matches_word_starts_only(self) -> None:
        # "unstable" must not count as "stable".
        result = grade(ACIDITY, "It is unstable")
        assert result.score == 0

    def test_empty_answer(self) -> None:
        assert not grade(ACIDITY, "   ").correct
