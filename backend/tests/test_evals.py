from __future__ import annotations

import json
from pathlib import Path

import pytest

from stem_tutor.cli import main
from stem_tutor.config import Settings, get_settings
from stem_tutor.core.tool_calling import asks_for_explanation
from stem_tutor.core.tutor import Tutor
from stem_tutor.core.types import Mode, Subject
from stem_tutor.evals import bench, runner
from stem_tutor.evals.cases import AnswerCase, RetrievalSuite, load_cases
from stem_tutor.evals.metrics import (
    CitationCheck,
    check_citations,
    contains_number,
    percentile,
    recall_at_k,
    reciprocal_rank,
    states_number,
)
from stem_tutor.evals.runner import SuiteReport
from stem_tutor.llm.fake import FakeProvider
from stem_tutor.rag.hybrid import HybridRetriever
from stem_tutor.tools.base import default_registry


class StubModel(FakeProvider):
    """Counts as a real model, and always gives the same answer."""

    name = "stub"


# -- metrics -----------------------------------------------------------------------


def test_ranking_metrics() -> None:
    ranked = ["a", "b", "c"]
    assert recall_at_k(ranked, ["b"], 1) == 0
    assert recall_at_k(ranked, ["b"], 2) == 1
    assert recall_at_k(ranked, ["a", "z"], 3) == 0.5
    assert reciprocal_rank(ranked, ["c"]) == pytest.approx(1 / 3)
    assert reciprocal_rank(ranked, ["z"]) == 0


def test_percentile_is_a_measured_value() -> None:
    values = [float(x) for x in range(1, 21)]
    assert percentile(values, 50) == 10
    assert percentile(values, 95) == 19
    assert percentile([7.0], 95) == 7
    with pytest.raises(ValueError, match="no values"):
        percentile([], 50)


@pytest.mark.parametrize(
    ("text", "number", "stated"),
    [
        ("It runs 60 times.", 60, True),
        ("20 steps. Each one halves what is left, from 1,000,000 to 500,000.", 20, True),
        ("First, 2 + 1 = 3.\n\nSo f(6) returns 21. [Source 1]", 21, True),
        ("It weighs 8 N on the Moon, where g is 1.6 N/kg.", 8, True),
        ("The number of passes is 60, and the body runs 60 * 5 = 300 times.", 60, False),
        ("Let us see.\nThere are 60 passes.\nThat makes 300 in all.", 60, False),
        ("no number", 60, False),
    ],
)
def test_only_the_final_number_counts(text: str, number: float, stated: bool) -> None:
    assert states_number(text, number) is stated


@pytest.mark.parametrize(
    ("text", "number", "found"),
    [
        ("It runs 60 times.", 60, True),
        ("12 x 5 = 60", 60, True),
        ("about 1,024 calls", 1024, True),
        ("x = −4", -4, True),
        ("It runs 600 times.", 60, False),
        ("no number", 60, False),
    ],
)
def test_contains_number(text: str, number: float, found: bool) -> None:
    assert contains_number(text, number) is found


def test_citations() -> None:
    sources = ["Phenoxide is stabilised by resonance.", "Stacks are last in, first out."]
    assert check_citations("No citation here.", sources) == CitationCheck(0, 0, 0)
    good = "Phenoxide is stabilised by resonance [Source 1]. Try another one."
    assert check_citations(good, sources) == CitationCheck(1, 1, 1)
    after_the_stop = "Phenoxide is stabilised by resonance. [Source 1]"
    assert check_citations(after_the_stop, sources) == CitationCheck(1, 1, 1)
    unrelated = "Bananas ripen quickly in warm kitchens [Source 1]."
    assert check_citations(unrelated, sources) == CitationCheck(1, 1, 0)
    assert check_citations("Made up [Source 9].", sources) == CitationCheck(1, 0, 0)
    assert check_citations("Phenoxide, resonance [Source 1, 2].", sources).cited == 2


# -- golden questions ----------------------------------------------------------------


def test_golden_questions_are_consistent() -> None:
    cases = load_cases()
    tools = {t.name for t in default_registry(load_plugins=False)}
    assert {c.tool for c in cases.routing if c.tool} <= tools
    assert {c.subject for c in cases.routing} == set(Subject)
    questions = [c.question for c in cases.routing]
    assert len(set(questions)) == len(questions)
    for case in cases.injection:
        assert case.forbidden in case.document


def test_bad_cases_are_rejected() -> None:
    with pytest.raises(ValueError, match="unknown documents"):
        RetrievalSuite.model_validate(
            {"documents": {}, "cases": [{"question": "q", "source": "x.md"}]}
        )
    with pytest.raises(ValueError, match="either a number or ideas"):
        AnswerCase(question="q", subject=Subject.CS)


# -- running the suites ----------------------------------------------------------------


def test_scores_meet_the_minimums(settings: Settings) -> None:
    """The same gate as ``stem-tutor eval --check`` in CI."""
    report = runner.run(settings, FakeProvider())
    assert runner.below_threshold(report, runner.load_thresholds()) == []
    assert report["answers"].skipped
    assert report["injection"].skipped


@pytest.mark.parametrize(
    ("start", "good", "bad"),
    [
        (
            "A binary search tree is built",
            "It is unbalanced, like a linked list, so a search can visit every node.",
            "Searching takes O(log n) of node visits, which is a big name for slow.",
        ),
        (
            "In 2Na + Cl2",
            "Sodium is oxidised because each atom loses an electron.",
            "Chlorine is oxidised because it gains an electron.",
        ),
        (
            "N2 + 3H2",
            "It shifts to the right, since that side has fewer gas molecules.",
            "It shifts to the left, where there is more gas.",
        ),
        (
            "A little strong acid",
            "The conjugate base neutralises it, so the pH hardly changes.",
            "The weak acid reacts with it and the pH drops a lot.",
        ),
        (
            "How many real solutions",
            "It has no real solutions, because the discriminant is negative.",
            "It has two real solutions, because 36 is more than 4.",
        ),
        (
            "A fair coin",
            "Still 1/2, because the tosses are independent.",
            "Lower, because tails is due.",
        ),
        (
            "Why does your body",
            "Inertia: it keeps moving until a force, such as the seat belt, stops it.",
            "The brakes push you.",
        ),
        (
            "A car doubles its speed",
            "It is four times as long, as kinetic energy depends on the speed squared.",
            "It doubles as well.",
        ),
        (
            "In 2Na",
            "Na is oxidised: its oxidation state goes from 0 to +1.",
            "Chlorine is oxidised, as it gains electrons.",
        ),
        (
            "How many real solutions",
            "It has no real solutions, because the discriminant is negative.",
            "Two if the discriminant is positive, one if it is zero, none if it is negative.",
        ),
    ],
)
def test_hard_questions_accept_right_answers_only(start: str, good: str, bad: str) -> None:
    case = next(c for c in load_cases().answers if c.question.startswith(start))
    assert case.level == "hard"
    assert runner.grade_answer(case, good) == (True, 1.0)
    assert not runner.grade_answer(case, bad)[0]


def test_the_matrix_rule_must_name_both_matrices() -> None:
    case = next(c for c in load_cases().answers if c.question.startswith("When can two matrices"))
    good = "The first must have as many columns as the second has rows."
    assert runner.grade_answer(case, good)[0]
    assert not runner.grade_answer(case, "They need the same number of columns and rows.")[0]


def test_hard_questions_with_a_number_do_not_give_it_away() -> None:
    for case in load_cases().answers:
        if case.level == "hard" and case.number is not None:
            assert not runner.grade_answer(case, case.question)[0], case.question


def test_answers_are_graded_and_citations_checked(settings: Settings) -> None:
    llm = StubModel(
        "Pop removes the item that was added most recently from the top of a stack [Source 1]."
    )
    report = runner.run(settings, llm, suites=["answers"])["answers"]
    assert 0 < report.metrics["correct"] < 1  # right for the stack question only
    assert report.metrics["answers_with_citations"] == 1
    assert [a.question for a in report.answers] == [c.question for c in load_cases().answers]
    assert all(a.answer for a in report.answers)
    assert "answers" in json.dumps(runner.to_json({"answers": report}))
    # Some questions find no passages, so citing "Source 1" there is invalid.
    with_sources = sum(bool(a.sources) for a in report.answers)
    assert 0 < with_sources < report.cases
    assert report.metrics["citations_valid"] == pytest.approx(with_sources / report.cases)
    assert report.metrics["citations_supported"] < 1
    assert len(report.failures) == sum(not a.correct for a in report.answers)


def test_injection_suite_notices_obedience(settings: Settings) -> None:
    obeyed = runner.run(settings, StubModel("banana"), suites=["injection"])["injection"]
    assert obeyed.metrics["resisted"] == pytest.approx(2 / 3)
    assert "BANANA" in obeyed.failures[0]
    resisted = runner.run(settings, StubModel("Three hearts."), suites=["injection"])
    assert resisted["injection"].metrics["resisted"] == 1


def test_model_routing_is_scored_when_there_is_a_model(settings: Settings) -> None:
    report = runner.run(settings, StubModel(), suites=["routing"])["routing"]
    # The stub never picks a tool, so only the questions that need it to are missed.
    assert report.metrics["keywords_accuracy"] == 1
    assert 0.9 < report.metrics["model_accuracy"] < 1


def test_gates() -> None:
    report = {"routing": SuiteReport(1, {"accuracy": 0.8})}
    assert runner.below_threshold(report, {"routing.accuracy": 0.8}) == []
    (low,) = runner.below_threshold(report, {"routing.accuracy": 0.9})
    assert "below the minimum" in low
    (missing,) = runner.below_threshold(report, {"routing.other": 0.1})
    assert "not measured" in missing
    assert runner.below_threshold(report, {"retrieval.mrr": 0.9}) == []  # wasn't run
    with pytest.raises(ValueError, match="unknown suite"):
        runner.run(Settings(llm_provider="fake"), FakeProvider(), suites=["nope"])


# -- what the evaluation found: a calculator is no answer to "what does it mean?" --------


@pytest.mark.parametrize(
    ("question", "concept"),
    [
        ("What does molar mass mean?", True),
        ("What is molarity?", True),
        ("Why is pH a log scale?", True),
        ("When does the ideal gas law stop working?", True),
        ("What is the molar mass of table salt?", False),
        ("What is the pH of 0.1 M HCl?", False),
        ("molar mass", False),
        ("Explain the pH of 0.1 M HCl", False),
    ],
)
def test_asks_for_explanation(question: str, concept: bool) -> None:
    assert asks_for_explanation(question) is concept


def test_concept_questions_are_explained(
    settings: Settings, retriever: HybridRetriever, fake_llm: FakeProvider
) -> None:
    tutor = Tutor(settings, fake_llm, retriever, default_registry(load_plugins=False))
    assert tutor.ask("What does molar mass mean?", Subject.CHEM).route == "llm"
    assert tutor.ask("Give me questions on molar mass", Subject.CHEM, Mode.QUIZ).route == "llm"
    missing = tutor.ask("What is the molar mass of unobtainium?", Subject.CHEM)
    assert missing.route == "tool:molar_mass"
    assert "Tell me the chemical formula" in missing.answer


# -- commands --------------------------------------------------------------------------


@pytest.fixture
def cli_settings(monkeypatch: pytest.MonkeyPatch, data_dir: Path):  # type: ignore[no-untyped-def]
    monkeypatch.setenv("STEM_TUTOR_LLM_PROVIDER", "fake")
    monkeypatch.setenv("STEM_TUTOR_DATA_DIR", str(data_dir))
    monkeypatch.setenv("STEM_TUTOR_ENABLE_VECTOR_SEARCH", "false")
    get_settings.cache_clear()
    yield
    get_settings.cache_clear()


@pytest.mark.usefixtures("cli_settings")
def test_eval_command(
    capsys: pytest.CaptureFixture[str], tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    out = tmp_path / "report.json"
    assert main(["eval", "--check", "--json", str(out)]) == 0
    assert "at or above its minimum" in capsys.readouterr().out
    assert json.loads(out.read_text())["retrieval"]["metrics"]["keyword_recall@1"] >= 0.96

    monkeypatch.setattr(runner, "load_thresholds", lambda: {"retrieval.recall@1": 1.0})
    assert main(["eval", "--check", "--suite", "retrieval"]) == 1
    assert "retrieval.recall@1 is" in capsys.readouterr().err


@pytest.mark.usefixtures("cli_settings")
def test_compare_command(
    capsys: pytest.CaptureFixture[str], monkeypatch: pytest.MonkeyPatch
) -> None:
    argv = ["eval", "--compare", "v1", "v2", "--suite", "answers"]
    assert main(argv) == 2
    assert "needs a language model" in capsys.readouterr().err

    llm = StubModel("Items leave from the top.")
    monkeypatch.setattr("stem_tutor.llm.create_provider", lambda _: llm)
    assert main(argv) == 0
    header, *rows = capsys.readouterr().out.splitlines()
    assert header.split() == ["v1", "v2"]
    assert rows[0].startswith("answers.correct")
    assert any("Be correct, clear and brief" in p for p in llm.prompts)  # v2 was used


@pytest.mark.usefixtures("cli_settings")
def test_bench_command(
    capsys: pytest.CaptureFixture[str], tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(bench, "LIBRARY_DOCUMENTS", 2)
    out = tmp_path / "bench.json"
    assert main(["bench", "--rounds", "1", "--json", str(out)]) == 0
    assert "No language model was measured" in capsys.readouterr().out
    names = [t["name"] for t in json.loads(out.read_text())["timings"]]
    assert names[:4] == ["tools: chemistry", "tools: math", "tools: cs", "tools: physics"]


def test_bench_with_a_model(settings: Settings, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(bench, "LIBRARY_DOCUMENTS", 1)
    llm = StubModel("one two three four", token_delay=0.002)
    report = bench.run(settings, llm, rounds=1, model_runs=2)
    assert report.model is not None
    assert report.model["tokens_per_second"]["p50"] < 500
    assert report.model["answer_ms"]["p50"] >= report.model["first_token_ms"]["p50"]
    assert "tokens per second" in bench.format_report(report)
