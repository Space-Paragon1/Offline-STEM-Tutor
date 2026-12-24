from __future__ import annotations

import json
import random
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

import pytest

from stem_tutor.learning import (
    BUILTIN_PACKS_DIR,
    Learning,
    PackError,
    QuestionBank,
    UnknownQuestionError,
    UnknownSkillError,
    load_pack,
)
from stem_tutor.learning.generators import (
    MOLAR_MASS_FORMULAS,
    ComplexityGenerator,
    DerivativeGenerator,
    Generator,
    IntegralGenerator,
    LinearGenerator,
    MolarityGenerator,
    MolarMassGenerator,
    QuadraticGenerator,
)
from stem_tutor.learning.grading import grade
from stem_tutor.learning.models import MultipleChoice, Numeric, ShortAnswer
from stem_tutor.learning.service import streak
from stem_tutor.storage.learning import LearningStore
from stem_tutor.tools.formula import molar_mass
from stem_tutor.tools.mathematics import engine


class Clock:
    def __init__(self, start: datetime) -> None:
        self.now = start

    def __call__(self) -> datetime:
        return self.now

    def advance(self, **kwargs: float) -> None:
        self.now += timedelta(**kwargs)


@pytest.fixture
def bank() -> QuestionBank:
    return QuestionBank.load(BUILTIN_PACKS_DIR)


@pytest.fixture
def clock() -> Clock:
    return Clock(datetime(2026, 12, 1, 12, tzinfo=timezone.utc))


@pytest.fixture
def learning(tmp_path: Path, bank: QuestionBank, clock: Clock) -> Learning:
    return Learning(bank, LearningStore(tmp_path / "tutor.db"), clock=clock)


def correct_answer(q: object) -> str:
    if isinstance(q, MultipleChoice):
        return str(q.answer)
    if isinstance(q, Numeric):
        return repr(q.answer)
    assert isinstance(q, ShortAnswer)
    return q.sample_answer


# ---------------------------------------------------------------------------
# Packs
# ---------------------------------------------------------------------------


class TestPacks:
    def test_builtin_packs_load(self, bank: QuestionBank) -> None:
        assert set(bank.packs) == {"intro-chemistry", "intro-cs", "intro-math", "intro-physics"}
        assert len(bank.skills_for("chem")) == 5
        assert len(bank.skills_for("cs")) == 5
        assert len(bank.skills_for("math")) == 4
        assert len(bank.skills_for("physics")) == 5
        assert all(bank.has_questions(s) for s in bank.skills)

    def test_every_sample_answer_and_key_grades_correct(self, bank: QuestionBank) -> None:
        """The packs' own answers must pass their own grading."""
        for pack in bank.packs.values():
            for q in pack.questions:
                assert grade(q, correct_answer(q)).correct, q.id

    def test_rejects_unknown_skill(self, tmp_path: Path) -> None:
        bad = {
            "id": "bad", "name": "Bad", "version": "1.0.0",
            "skills": [{"id": "a", "name": "A", "subject": "cs"}],
            "questions": [{"kind": "numeric", "id": "q1", "skill": "nope", "prompt": "?",
                           "answer": 1}],
        }  # fmt: skip
        path = tmp_path / "bad.json"
        path.write_text(json.dumps(bad))
        with pytest.raises(PackError, match="unknown skill"):
            load_pack(path)

    @pytest.mark.parametrize(
        ("change", "message"),
        [
            ({"version": "1.0"}, "version"),
            ({"id": "Bad Id"}, "id"),
            ({"questions": [{"kind": "multiple_choice", "id": "q", "skill": "a", "prompt": "?",
                             "options": ["x", "y"], "answer": 5}]}, "out of range"),
            ({"questions": [{"kind": "numeric", "id": "gen:x", "skill": "a", "prompt": "?",
                             "answer": 1}]}, "reserved"),
        ],
    )  # fmt: skip
    def test_validation(self, tmp_path: Path, change: dict[str, object], message: str) -> None:
        pack = {"id": "p", "name": "P", "version": "1.0.0",
                "skills": [{"id": "a", "name": "A", "subject": "cs"}]}  # fmt: skip
        pack.update(change)
        path = tmp_path / "p.json"
        path.write_text(json.dumps(pack))
        with pytest.raises(PackError, match=message):
            load_pack(path)

    def test_user_packs_add_skills_and_invalid_ones_are_skipped(self, tmp_path: Path) -> None:
        (tmp_path / "broken.json").write_text("{not json")
        (tmp_path / "physics.json").write_text(json.dumps({
            "id": "physics", "name": "Physics", "version": "0.1.0",
            "skills": [{"id": "kinematics", "name": "Kinematics", "subject": "cs"}],
            "questions": [{"kind": "numeric", "id": "v", "skill": "kinematics",
                           "prompt": "?", "answer": 3}],
        }))  # fmt: skip
        bank = QuestionBank.load(BUILTIN_PACKS_DIR, tmp_path)
        assert "physics" in bank.packs
        assert bank.pack_of("kinematics") == "physics"
        assert bank.get("v") is not None

    def test_duplicate_skill_ids_keep_the_first(self, tmp_path: Path) -> None:
        (tmp_path / "dup.json").write_text(json.dumps({
            "id": "dup", "name": "Dup", "version": "1.0.0",
            "skills": [{"id": "recursion", "name": "Other recursion", "subject": "cs"}],
        }))  # fmt: skip
        bank = QuestionBank.load(BUILTIN_PACKS_DIR, tmp_path)
        assert bank.skills["recursion"].name == "Recursion"


# ---------------------------------------------------------------------------
# Generators
# ---------------------------------------------------------------------------


class TestGenerators:
    def test_molar_mass_matches_the_tool(self) -> None:
        gen = MolarMassGenerator()
        for formula in MOLAR_MASS_FORMULAS:
            q = gen.rebuild(f"gen:molar-mass:{formula}")
            assert isinstance(q, Numeric)
            assert q.answer == pytest.approx(molar_mass(formula), abs=1e-3)

    def test_molarity_answer(self) -> None:
        q = MolarityGenerator().rebuild("gen:molarity:NaCl:10:500")
        assert isinstance(q, Numeric)
        assert q.answer == pytest.approx(10 / 58.44 / 0.5, rel=1e-3)
        assert grade(q, "0.342 M").correct

    @pytest.mark.parametrize(
        "qid",
        ["gen:molar-mass:Unobtainium", "gen:molarity:NaCl:7:500", "gen:molarity:NaCl:10",
         "gen:complexity:bogus:best", "gen:nothing"],
    )  # fmt: skip
    def test_invalid_ids_are_rejected(self, bank: QuestionBank, qid: str) -> None:
        assert bank.get(qid) is None

    def test_complexity_rebuilds_the_same_option_order(self) -> None:
        gen = ComplexityGenerator()
        q = gen.generate(random.Random(3))
        again = gen.rebuild(q.id)
        assert again == q
        assert isinstance(q, MultipleChoice)
        assert len(set(q.options)) == 4

    def test_generated_questions_grade_their_own_answers(self) -> None:
        rng = random.Random(0)
        for gen in (MolarMassGenerator(), MolarityGenerator(), ComplexityGenerator()):
            for _ in range(25):
                q = gen.generate(rng)
                assert grade(q, correct_answer(q)).correct, q.id


# ---------------------------------------------------------------------------
# Service
# ---------------------------------------------------------------------------


class TestMathGenerators:
    """The generators do plain integer arithmetic; SymPy checks them independently."""

    @staticmethod
    def _sample(generator: Generator) -> list[Numeric]:
        rng = random.Random(1)
        questions = [generator.generate(rng) for _ in range(15)]
        for q in questions:
            assert generator.rebuild(q.id) == q
            assert isinstance(q, Numeric)
            assert grade(q, str(int(q.answer))).correct
            assert not grade(q, str(int(q.answer) + 1)).correct
        return questions  # type: ignore[return-value]

    @staticmethod
    def _plain(text: str) -> str:
        return text.replace("−", "-")

    def test_linear(self) -> None:
        for q in self._sample(LinearGenerator()):
            equation = self._plain(q.prompt.removeprefix("Solve ").split(". ")[0])
            assert engine.solve(equation)[1]["values"] == [q.answer]

    def test_quadratic(self) -> None:
        for q in self._sample(QuadraticGenerator()):
            equation = self._plain(q.prompt.removeprefix("Solve ").split(". ")[0])
            assert max(engine.solve(equation)[1]["values"]) == q.answer

    def test_derivative(self) -> None:
        for q in self._sample(DerivativeGenerator()):
            f, rest = self._plain(q.prompt.removeprefix("f(x) = ")).split(". What is f′(")
            assert engine.differentiate(f, at=rest.rstrip(")?"))[1]["approx"] == q.answer

    def test_integral(self) -> None:
        for q in self._sample(IntegralGenerator()):
            body = self._plain(q.prompt.removeprefix("What is the integral of ").rstrip("?"))
            f, upper = body.split(" from 0 to ")
            assert engine.integrate(f, lower="0", upper=upper)[1]["approx"] == q.answer

    @pytest.mark.parametrize(
        "qid",
        [
            "gen:linear-equations:3:5",
            "gen:linear-equations:1:5:2",  # out of range
            "gen:linear-equations:3:0:2",
            "gen:quadratics:5:2",
            "gen:derivatives:a:b:c:d",
            "gen:integrals:1:1:1:99",
        ],
    )
    def test_invalid_ids(self, bank: QuestionBank, qid: str) -> None:
        assert bank.get(qid) is None


class TestQuiz:
    def test_one_skill(self, learning: Learning) -> None:
        questions = learning.quiz(skill_id="recursion", count=4, rng=random.Random(1))
        assert len(questions) == 4
        assert {q.skill for q in questions} == {"recursion"}
        assert len({q.id for q in questions}) == 4

    def test_stops_when_a_skill_runs_out(self, learning: Learning) -> None:
        # The recursion skill has four written questions and no generator.
        assert len(learning.quiz(skill_id="recursion", count=20, rng=random.Random(1))) == 4

    def test_generated_skill_fills_any_length(self, learning: Learning) -> None:
        questions = learning.quiz(skill_id="molar-mass", count=12, rng=random.Random(2))
        assert len(questions) == 12

    def test_mix_stays_in_subject(self, learning: Learning) -> None:
        questions = learning.quiz(subject="chem", count=6, rng=random.Random(4))
        assert len(questions) == 6
        assert all(learning.bank.skills[q.skill].subject == "chem" for q in questions)

    def test_mix_puts_due_skills_first(self, learning: Learning, clock: Clock) -> None:
        q = learning.quiz(skill_id="hashing", count=1, rng=random.Random(0))[0]
        learning.answer(q.id, correct_answer(q))
        clock.advance(days=30)
        questions = learning.quiz(subject="cs", count=3, rng=random.Random(0))
        assert questions[0].skill == "hashing"

    def test_unknown_skill(self, learning: Learning) -> None:
        with pytest.raises(UnknownSkillError):
            learning.quiz(skill_id="alchemy")


class TestAnswer:
    def test_correct_answer_updates_mastery_and_schedule(
        self, learning: Learning, clock: Clock
    ) -> None:
        result = learning.answer("cs-lifo", "Stack")
        assert result.grade.correct
        assert result.progress.mastery > result.mastery_before
        assert result.progress.attempts == 1
        assert result.progress.due is not None
        assert result.progress.due > clock.now
        assert result.progress.status == "learning"

    def test_wrong_answer_lowers_mastery(self, learning: Learning) -> None:
        learning.answer("cs-lifo", "Stack")
        result = learning.answer("cs-fifo", "Stack")
        assert not result.grade.correct
        assert result.progress.mastery < result.mastery_before
        assert result.progress.correct == 1
        assert result.progress.attempts == 2

    def test_mastery_and_due_status(self, learning: Learning, clock: Clock) -> None:
        for _ in range(6):
            learning.answer("cs-lifo", "0")
        skill = {s.skill.id: s for s in learning.skill_progress("cs")}["data-structures"]
        assert skill.status == "mastered"
        clock.advance(days=400)
        skill = {s.skill.id: s for s in learning.skill_progress("cs")}["data-structures"]
        assert skill.status == "due"

    def test_generated_question_can_be_answered(self, learning: Learning) -> None:
        result = learning.answer("gen:molar-mass:H2O", "18.02 g/mol")
        assert result.grade.correct
        assert result.question.skill == "molar-mass"

    def test_unknown_question(self, learning: Learning) -> None:
        with pytest.raises(UnknownQuestionError):
            learning.answer("nope", "1")


class TestProgress:
    def test_new_student(self, learning: Learning) -> None:
        p = learning.progress("chem")
        assert p.attempts == 0
        assert p.streak_days == 0
        assert {s.status for s in p.skills} == {"new"}
        assert p.suggestion.skill_id == "molar-mass"
        assert "Start" in p.suggestion.reason

    def test_suggests_the_weakest_skill(self, learning: Learning) -> None:
        learning.answer("cs-lifo", "Stack")
        learning.answer("cs-collision", "3")
        p = learning.progress("cs")
        assert p.suggestion.skill_id == "hashing"
        assert p.attempts == 2
        assert p.correct == 1

    def test_moves_on_to_new_skills_once_current_ones_are_strong(self, learning: Learning) -> None:
        learning.answer("gen:molar-mass:H2O", "18.015")
        learning.answer("gen:molar-mass:NaCl", "58.44")
        p = learning.progress("chem")
        assert p.suggestion.skill_id == "molarity"
        assert p.suggestion.reason == "Start something new: Molarity."

    def test_suggests_due_reviews_first(self, learning: Learning, clock: Clock) -> None:
        learning.answer("cs-lifo", "Stack")
        learning.answer("cs-collision", "3")
        clock.advance(days=30)
        p = learning.progress("cs")
        assert p.due_count == 2
        assert "due for review" in p.suggestion.reason

    def test_subject_filter(self, learning: Learning) -> None:
        learning.answer("cs-lifo", "Stack")
        assert learning.progress("chem").attempts == 0
        assert learning.progress().attempts == 1

    def test_streak_counts_consecutive_days(self, learning: Learning, clock: Clock) -> None:
        for _ in range(3):
            learning.answer("cs-lifo", "Stack")
            clock.advance(days=1)
        # Today has no attempt yet, so the streak still counts up to yesterday.
        assert learning.progress().streak_days == 3
        clock.advance(days=1)
        assert learning.progress().streak_days == 0

    def test_reset(self, learning: Learning) -> None:
        learning.answer("cs-lifo", "Stack")
        learning.reset()
        assert learning.progress().attempts == 0


def test_streak_helper() -> None:
    today = date(2026, 12, 10)
    days = {today, today - timedelta(days=1), today - timedelta(days=3)}
    assert streak(days, today) == 2
    assert streak(days - {today}, today) == 1
    assert streak(set(), today) == 0
