"""Speed and memory on this computer.

The tools and the search run on fixed inputs, so two computers can be compared. The
model part runs only when a real model is installed.
"""

from __future__ import annotations

import logging
import os
import platform
import random
import subprocess
import sys
import tempfile
import time
from collections.abc import Callable, Sequence
from dataclasses import asdict, dataclass, field
from functools import partial
from pathlib import Path
from typing import Any

from stem_tutor import __version__
from stem_tutor.config import Settings
from stem_tutor.core.tutor import Tutor
from stem_tutor.core.types import Subject
from stem_tutor.evals.cases import load_cases
from stem_tutor.evals.metrics import percentile
from stem_tutor.evals.runner import has_real_model
from stem_tutor.llm.base import LLMProvider
from stem_tutor.models.manager import total_ram_gb
from stem_tutor.rag.hybrid import HybridRetriever
from stem_tutor.tools.base import ToolRegistry, default_registry

LIBRARY_DOCUMENTS = 200  # about 5,000 passages: a shelf of textbooks
WORDS_PER_DOCUMENT = 3_000
ANSWER_TOKENS = 128


@dataclass
class Timing:
    name: str
    p50_ms: float
    p95_ms: float
    runs: int


@dataclass
class BenchReport:
    system: dict[str, Any]
    timings: list[Timing] = field(default_factory=list)
    model: dict[str, Any] | None = None
    peak_memory_mb: float | None = None

    def to_json(self) -> dict[str, Any]:
        return asdict(self)


def peak_memory_mb() -> float | None:
    """The most memory this process has used so far. Unknown on Windows."""
    try:
        import resource
    except ImportError:
        return None
    peak = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss
    return round(peak / (1024 * 1024 if sys.platform == "darwin" else 1024), 1)


def _cpu_name() -> str:
    if sys.platform == "darwin":  # platform.processor() only says "arm"
        command = ["/usr/sbin/sysctl", "-n", "machdep.cpu.brand_string"]
        result = subprocess.run(command, capture_output=True, text=True, check=False)
        if name := result.stdout.strip():
            return name
    try:
        for line in Path("/proc/cpuinfo").read_text(encoding="utf-8").splitlines():
            if line.startswith("model name"):
                return line.partition(":")[2].strip()
    except OSError:
        pass
    return platform.processor() or platform.machine()


def system_info() -> dict[str, Any]:
    ram = total_ram_gb()
    return {
        "version": __version__,
        "os": f"{platform.system()} {platform.release()}",
        "cpu": _cpu_name(),
        "cores": os.cpu_count(),
        "ram_gb": None if ram is None else round(ram, 1),
        "python": platform.python_version(),
    }


def _time(name: str, calls: Sequence[Callable[[], object]], rounds: int) -> Timing:
    for call in calls:  # warm up: imports and caches are paid for once
        call()
    samples = []
    for _ in range(rounds):
        for call in calls:
            start = time.perf_counter()
            call()
            samples.append((time.perf_counter() - start) * 1000)
    return Timing(
        name, round(percentile(samples, 50), 3), round(percentile(samples, 95), 3), len(samples)
    )


def _bench_tools(rounds: int) -> list[Timing]:
    registry = default_registry(load_plugins=False)
    names = {
        Subject.CHEM: "chemistry",
        Subject.MATH: "math",
        Subject.CS: "cs",
        Subject.PHYSICS: "physics",
    }
    groups: dict[str, list[Callable[[], object]]] = {name: [] for name in names.values()}
    for case in load_cases().routing:
        tool = registry.find(case.question, case.subject)
        if tool is not None and tool.name == case.tool and not case.needs_model:
            groups[names[case.subject]].append(partial(tool.run, case.question))
    return [_time(f"tools: {name}", calls, rounds) for name, calls in groups.items() if calls]


def _bench_search(settings: Settings, rounds: int) -> list[Timing]:
    """Keyword search over a made-up library of realistic size."""
    suite = load_cases().retrieval
    rng = random.Random(0)
    letters = "abcdefghijklmnopqrstuvwxyz"
    vocabulary = ["".join(rng.choices(letters, k=rng.randint(3, 10))) for _ in range(20_000)]
    weights = [1 / (i + 1) for i in range(len(vocabulary))]  # few common words, many rare ones
    notes = list(suite.documents.values())
    with tempfile.TemporaryDirectory(prefix="stem-tutor-bench-") as folder:
        docs = Path(folder) / "docs"
        docs.mkdir()
        for i in range(LIBRARY_DOCUMENTS):
            filler = " ".join(rng.choices(vocabulary, weights, k=WORDS_PER_DOCUMENT))
            (docs / f"{i:03}.txt").write_text(f"{notes[i % len(notes)]} {filler}", "utf-8")
        retriever = HybridRetriever(Path(folder) / "index")
        start = time.perf_counter()
        passages = retriever.rebuild(docs, settings.chunk_size, settings.chunk_overlap)
        built = round((time.perf_counter() - start) * 1000, 1)
        search = _time(
            f"search: {passages:,} passages",
            [partial(retriever.retrieve, c.question) for c in suite.cases],
            max(1, rounds // 4),
        )
    return [Timing(f"index: {passages:,} passages", built, built, 1), search]


def _bench_model(settings: Settings, llm: LLMProvider, rounds: int) -> dict[str, Any]:
    cases = load_cases()
    s = settings.model_copy(update={"max_tokens": ANSWER_TOKENS, "enable_tracing": True})
    first, speed, total = [], [], []
    with tempfile.TemporaryDirectory(prefix="stem-tutor-bench-") as folder:
        docs = Path(folder) / "docs"
        docs.mkdir()
        for name, text in cases.retrieval.documents.items():
            (docs / name).write_text(text, "utf-8")
        retriever = HybridRetriever(Path(folder) / "index")
        retriever.rebuild(docs, s.chunk_size, s.chunk_overlap)
        tutor = Tutor(s, llm, retriever, ToolRegistry())
        questions = [c for c in cases.answers if c.number is None]
        tutor.ask(questions[-1].question, questions[-1].subject)  # warm up
        for i in range(rounds):
            case = questions[i % len(questions)]
            result = tutor.ask(case.question, case.subject)
            total.append(result.latency_ms)
            trace = tutor.tracing.get(result.trace_id or "")
            span = trace.spans[-1].attributes if trace and trace.spans else {}
            if "time_to_first_token_ms" in span:
                first.append(span["time_to_first_token_ms"])
            if "tokens_per_second" in span:
                speed.append(span["tokens_per_second"])

    def summary(values: list[float]) -> dict[str, float] | None:
        if not values:
            return None
        return {"p50": round(percentile(values, 50), 1), "p95": round(percentile(values, 95), 1)}

    return {
        "name": llm.model_name or llm.name,
        "runs": rounds,
        "max_tokens": ANSWER_TOKENS,
        "first_token_ms": summary(first),
        "answer_ms": summary(total),
        # For speed the slow end is the 5th percentile.
        "tokens_per_second": (
            speed and {"p50": round(percentile(speed, 50), 1), "p5": round(percentile(speed, 5), 1)}
        )
        or None,
    }


def run(settings: Settings, llm: LLMProvider, rounds: int = 20, model_runs: int = 5) -> BenchReport:
    log = logging.getLogger("stem_tutor")
    level = log.level
    log.setLevel(logging.WARNING)  # a log line per question would be part of what is timed
    try:
        report = BenchReport(system_info())
        report.timings = _bench_tools(rounds) + _bench_search(settings, rounds)
        llm.load()
        if has_real_model(llm):
            report.model = _bench_model(settings, llm, model_runs)
        report.peak_memory_mb = peak_memory_mb()
        return report
    finally:
        log.setLevel(level)


def format_report(report: BenchReport) -> str:
    """Markdown, ready to paste into docs/BENCHMARKS.md."""
    s = report.system
    ram = f", {s['ram_gb']} GB RAM" if s["ram_gb"] else ""
    lines = [
        f"stem-tutor {s['version']} on {s['cpu']} ({s['cores']} cores{ram}), "
        f"{s['os']}, Python {s['python']}",
        "",
        "| What | p50 | p95 | Runs |",
        "|---|---:|---:|---:|",
    ]
    lines += [
        f"| {t.name} | {t.p50_ms:g} ms | {t.p95_ms:g} ms | {t.runs} |" for t in report.timings
    ]
    if report.model:
        m = report.model
        rows = (("time to first token", m["first_token_ms"]), ("whole answer", m["answer_ms"]))
        for name, value in rows:
            if value:
                lines.append(
                    f"| {m['name']}: {name} | {value['p50']:g} ms | {value['p95']:g} ms "
                    f"| {m['runs']} |"
                )
        if speed := m["tokens_per_second"]:
            lines += [
                "",
                f"{m['name']}: {speed['p50']:g} tokens per second "
                f"(slowest 5%: {speed['p5']:g}), answers of up to {m['max_tokens']} tokens",
            ]
    else:
        lines += ["", "No language model was measured: none is installed."]
    if report.peak_memory_mb is not None:
        lines += ["", f"Peak memory of the backend process: {report.peak_memory_mb:,.0f} MB"]
    return "\n".join(lines)
