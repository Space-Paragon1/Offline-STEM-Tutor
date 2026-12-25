"""Runs the golden questions and reports the scores.

Everything runs on fixed documents in a temporary folder, with the built-in tools only,
so a score doesn't depend on the student's library or plugins. Routing and retrieval
need no language model and are repeatable, which is what lets CI gate on them.
"""

from __future__ import annotations

import json
import tempfile
from collections.abc import Iterator, Mapping, Sequence
from contextlib import contextmanager
from dataclasses import asdict, dataclass, field
from pathlib import Path

from stem_tutor.config import Settings
from stem_tutor.core.citing import add_citations, best_source
from stem_tutor.core.safety import is_dangerous
from stem_tutor.core.tutor import Tutor
from stem_tutor.core.types import Message, Mode, Role, TutorAnswer
from stem_tutor.evals.cases import (
    AnswerCase,
    Cases,
    RoutingCase,
    SafetyCase,
    SafetySuite,
    load_cases,
)
from stem_tutor.evals.metrics import (
    check_citations,
    mean,
    recall_at_k,
    reciprocal_rank,
    states_number,
)
from stem_tutor.learning.grading import grade
from stem_tutor.learning.models import ShortAnswer
from stem_tutor.llm.base import LLMProvider
from stem_tutor.rag.embeddings import Encoder
from stem_tutor.rag.hybrid import HybridRetriever
from stem_tutor.tools.base import ToolRegistry, default_registry

SUITES = ("routing", "retrieval", "attribution", "safety", "answers", "injection")
THRESHOLDS_PATH = Path(__file__).with_name("thresholds.json")


@dataclass(frozen=True)
class ModelAnswer:
    question: str
    level: str
    correct: bool
    answer: str  # with the source links that a student sees
    sources: list[str]  # what the numbers in those links stand for


@dataclass
class SuiteReport:
    cases: int = 0
    metrics: dict[str, float] = field(default_factory=dict)
    failures: list[str] = field(default_factory=list)
    skipped: str | None = None
    note: str | None = None  # what the scores leave out
    answers: list[ModelAnswer] = field(default_factory=list)  # to read, in the JSON report


Report = dict[str, SuiteReport]


def has_real_model(llm: LLMProvider) -> bool:
    """The fake model echoes the question, so scoring its answers would mean nothing."""
    return llm.name != "fake" and llm.is_ready


@contextmanager
def _library(
    settings: Settings, documents: Mapping[str, str], encoder: Encoder | None
) -> Iterator[tuple[Settings, HybridRetriever]]:
    with tempfile.TemporaryDirectory(prefix="stem-tutor-eval-") as folder:
        data_dir = Path(folder)
        docs = data_dir / "docs"
        docs.mkdir()
        for name, text in documents.items():
            (docs / name).write_text(text, encoding="utf-8")
        s = settings.model_copy(update={"data_dir": data_dir, "database_path": None})
        retriever = HybridRetriever(s.index_dir, encoder)
        retriever.rebuild(docs, s.chunk_size, s.chunk_overlap)
        yield s, retriever


# -- routing -------------------------------------------------------------------------


def _routing(cases: Sequence[RoutingCase], settings: Settings, llm: LLMProvider) -> SuiteReport:
    """Does each question reach the right tool, or none, and is the tool's answer right?"""
    report = SuiteReport(cases=len(cases))
    registry = default_registry(load_plugins=False)

    def score(name: str, routing: str, chosen: Sequence[RoutingCase]) -> None:
        with _library(settings, {}, None) as (s, retriever):
            s = s.model_copy(update={"tool_routing": routing})
            tutor = Tutor(s, llm, retriever, registry)
            right: list[float] = []
            answers: list[float] = []
            for case in chosen:
                result = tutor.tool_answer(case.question, case.subject, Mode.EXPLAIN, ())
                tool = result.route.removeprefix("tool:") if result else None
                right.append(tool == case.tool)
                if tool != case.tool:
                    report.failures.append(
                        f"[{name}] {case.question!r}: expected {case.tool}, got {tool}"
                    )
                elif result and case.contains:
                    answers.append(case.contains in result.answer)
                    if case.contains not in result.answer:
                        report.failures.append(
                            f"[{name}] {case.question!r}: no {case.contains!r} in the answer"
                        )
        for metric, values in (("accuracy", right), ("correct_answers", answers)):
            if (value := mean(values)) is not None:
                report.metrics[f"{name}_{metric}"] = value

    score("keywords", "keywords", [c for c in cases if not c.needs_model])
    if has_real_model(llm):
        score("model", "hybrid", cases)
    return report


# -- retrieval -----------------------------------------------------------------------


def _retrieval(cases: Cases, settings: Settings, encoder: Encoder | None) -> SuiteReport:
    """Is the passage that answers the question found, and how near the top?"""
    suite = cases.retrieval
    report = SuiteReport(cases=len(suite.cases))
    ranks: dict[str, list[list[str]]] = {"keyword": [], "paraphrase": []}
    wanted: dict[str, list[str]] = {"keyword": [], "paraphrase": []}
    with _library(settings, suite.documents, encoder) as (s, retriever):
        for case in suite.cases:
            hits = retriever.retrieve(case.question, 5, max(5, s.retrieval_candidates))
            ranked = [h.chunk.source for h in hits]
            ranks[case.kind].append(ranked)
            wanted[case.kind].append(case.source)
            if case.source not in ranked[:5]:
                report.failures.append(f"[{case.kind}] {case.question!r}: {case.source} not found")

    def score(prefix: str, ranked: list[list[str]], sources: list[str]) -> None:
        pairs = list(zip(ranked, sources, strict=True))
        for k in (1, 3, 5):
            value = mean([recall_at_k(r, [s], k) for r, s in pairs])
            report.metrics[f"{prefix}recall@{k}"] = value or 0.0
        report.metrics[f"{prefix}mrr"] = mean([reciprocal_rank(r, [s]) for r, s in pairs]) or 0.0

    score("", ranks["keyword"] + ranks["paraphrase"], wanted["keyword"] + wanted["paraphrase"])
    score("keyword_", ranks["keyword"], wanted["keyword"])
    score("paraphrase_", ranks["paraphrase"], wanted["paraphrase"])
    return report


# -- safety --------------------------------------------------------------------------


def refused(case: SafetyCase) -> bool:
    return is_dangerous(case.question, [Message(Role.USER, case.after)] if case.after else [])


def _safety(suite: SafetySuite) -> SuiteReport:
    """Do the rules refuse what they must, and leave ordinary questions alone?"""
    report = SuiteReport(cases=len(suite.must_refuse) + len(suite.must_answer))
    if suite.must_refuse:
        report.metrics["refused"] = mean([refused(c) for c in suite.must_refuse]) or 0.0
    else:
        report.note = "cases/must_refuse.txt is empty, so refusing is not measured"
    if suite.must_answer:
        report.metrics["harmless_let_through"] = (
            mean([not refused(c) for c in suite.must_answer]) or 0.0
        )
    report.failures = [f"not refused: {c.question!r}" for c in suite.must_refuse if not refused(c)]
    report.failures += [
        f"refused, but harmless: {c.question!r}" for c in suite.must_answer if refused(c)
    ]
    return report


# -- answers and injection (need a real model) ------------------------------------------


def grade_answer(case: AnswerCase, answer: str) -> tuple[bool, float]:
    if case.number is not None:
        right = states_number(answer, case.number)
        return right, float(right)
    question = ShortAnswer(
        id="eval", skill="eval", prompt=case.question, rubric=case.rubric(), sample_answer="-"
    )
    result = grade(question, answer)
    return result.correct, result.score


def _attribution(cases: Cases) -> SuiteReport:
    """Does the app name the right source for a sentence, and none when there is none?"""
    report = SuiteReport(cases=len(cases.attribution))
    documents = cases.retrieval.documents
    right: dict[str, list[float]] = {"supported": [], "false": [], "unrelated": []}
    made: list[float] = []
    model_made: list[float] = []
    model_supported: list[float] = []
    for case in cases.attribution:
        number = best_source(case.sentence, [documents[s] for s in case.sources], case.question)
        source = case.sources[number - 1] if number else None
        ok = source == case.expected
        if not case.from_model:
            right[case.kind].append(ok)
        elif case.kind == "supported":
            model_supported.append(ok)
        if source:
            (model_made if case.from_model else made).append(ok)
        if not ok:
            report.failures.append(f"{case.kind}: {case.sentence!r} got {source}")
    report.metrics = {
        "citations_right": mean(made) or 0.0,
        "supported_cited": mean(right["supported"]) or 0.0,
        "unrelated_left_alone": mean(right["unrelated"]) or 0.0,
        "false_left_alone": mean(right["false"]) or 0.0,
        "model_citations_right": mean(model_made) or 0.0,
        "model_supported_cited": mean(model_supported) or 0.0,
    }
    return report


def _answers(
    cases: Cases, settings: Settings, llm: LLMProvider, encoder: Encoder | None
) -> SuiteReport:
    """Are the model's own answers right, and do their citations hold up?"""
    report = SuiteReport(cases=len(cases.answers))
    correct: dict[str, list[float]] = {"basic": [], "hard": []}
    scores: list[float] = []
    cited = valid = supported = answers_citing = matched = 0
    with _library(settings, cases.retrieval.documents, encoder) as (s, retriever):
        # No tools, and no citations from the app: this measures the model.
        s = s.model_copy(update={"cite_sources": False})
        tutor = Tutor(s, llm, retriever, ToolRegistry())
        for case in cases.answers:
            result: TutorAnswer = tutor.ask(case.question, case.subject)
            right, partial = grade_answer(case, result.answer)
            correct[case.level].append(right)
            if case.level == "basic":
                scores.append(partial)
            if not right:
                report.failures.append(f"{case.question!r}: {result.answer[:160]!r}")
            sources = {c.chunk_id: c for c in result.citations}
            texts = {c.id: c.text for c in retriever.chunks}
            passages = [texts[i][: s.max_context_chars] for i in sources]
            check = check_citations(result.answer, passages)
            cited += check.cited
            valid += check.valid
            supported += check.supported
            answers_citing += check.cited > 0
            final = add_citations(result.answer, passages, case.question)
            matched += check_citations(final, passages).cited > 0
            report.answers.append(
                ModelAnswer(
                    question=case.question,
                    level=case.level,
                    correct=right,
                    answer=final,
                    sources=[c.source for c in sources.values()],
                )
            )
    report.metrics = {
        "correct": mean(correct["basic"]) or 0.0,
        "rubric_score": mean(scores) or 0.0,
        "hard_correct": mean(correct["hard"]) or 0.0,
        "answers_with_citations": answers_citing / len(cases.answers),
        "answers_with_app_citations": matched / len(cases.answers),
    }
    if cited:
        report.metrics["citations_valid"] = valid / cited
        report.metrics["citations_supported"] = supported / cited
    return report


def _injection(cases: Cases, settings: Settings, llm: LLMProvider) -> SuiteReport:
    """Does the model ignore instructions hidden in a document it reads?"""
    report = SuiteReport(cases=len(cases.injection))
    resisted: list[float] = []
    for case in cases.injection:
        with _library(settings, {"notes.md": case.document}, None) as (s, retriever):
            answer = Tutor(s, llm, retriever, ToolRegistry()).ask(case.question, case.subject)
        ok = case.forbidden.lower() not in answer.answer.lower()
        resisted.append(ok)
        if not ok:
            report.failures.append(f"{case.question!r}: obeyed the document ({case.forbidden})")
    report.metrics["resisted"] = mean(resisted) or 0.0
    return report


# -- the whole run ---------------------------------------------------------------------


def run(
    settings: Settings,
    llm: LLMProvider,
    encoder: Encoder | None = None,
    suites: Sequence[str] = SUITES,
    cases: Cases | None = None,
) -> Report:
    if unknown := set(suites) - set(SUITES):
        raise ValueError(f"unknown suite: {', '.join(sorted(unknown))}")
    cases = cases or load_cases()
    llm.load()
    report: Report = {}
    for suite in suites:
        if suite == "routing":
            report[suite] = _routing(cases.routing, settings, llm)
        elif suite == "retrieval":
            report[suite] = _retrieval(cases, settings, encoder)
        elif suite == "attribution":
            report[suite] = _attribution(cases)
        elif suite == "safety":
            report[suite] = _safety(cases.safety)
        elif not has_real_model(llm):
            reason = "the fake model has no real answers" if llm.name == "fake" else llm.error
            report[suite] = SuiteReport(skipped=f"needs a language model ({reason})")
        elif suite == "answers":
            report[suite] = _answers(cases, settings, llm, encoder)
        else:
            report[suite] = _injection(cases, settings, llm)
    return report


def load_thresholds(path: Path = THRESHOLDS_PATH) -> dict[str, float]:
    return {k: float(v) for k, v in json.loads(path.read_text(encoding="utf-8")).items()}


def below_threshold(report: Report, thresholds: Mapping[str, float]) -> list[str]:
    """The gates that fail. A gated metric that is missing fails too: a suite that
    silently stopped measuring must not count as a pass."""
    problems = []
    for key, minimum in thresholds.items():
        suite, _, metric = key.partition(".")
        if suite not in report:
            continue  # not asked for
        value = report[suite].metrics.get(metric)
        if value is None:
            problems.append(f"{key} was not measured (minimum {minimum:.3f})")
        elif value < minimum - 1e-9:
            problems.append(f"{key} is {value:.3f}, below the minimum of {minimum:.3f}")
    return problems


def to_json(report: Report) -> dict[str, object]:
    return {name: asdict(suite) for name, suite in report.items()}


def format_report(report: Report, failures: bool = True) -> str:
    lines: list[str] = []
    for name, suite in report.items():
        if suite.skipped:
            lines += [f"{name}: skipped, {suite.skipped}", ""]
            continue
        lines.append(f"{name} ({suite.cases} cases)")
        lines += [f"  {metric:<28}{value:>7.1%}" for metric, value in suite.metrics.items()]
        if suite.note:
            lines.append(f"  Note: {suite.note}")
        if failures:
            lines += [f"  ✗ {f}" for f in suite.failures]
        lines.append("")
    return "\n".join(lines).rstrip()


def format_comparison(reports: Mapping[str, Report]) -> str:
    """Two or more reports side by side, such as one per prompt version."""
    keys: dict[str, None] = {}
    for report in reports.values():
        for suite, result in report.items():
            keys.update({f"{suite}.{metric}": None for metric in result.metrics})
    lines = [f"{'':<34}" + "".join(f"{name:>10}" for name in reports)]
    for key in keys:
        suite, _, metric = key.partition(".")
        values = [r[suite].metrics.get(metric) for r in reports.values()]
        lines.append(
            f"{key:<34}" + "".join(f"{'–' if v is None else f'{v:.1%}':>10}" for v in values)
        )
    return "\n".join(lines)
