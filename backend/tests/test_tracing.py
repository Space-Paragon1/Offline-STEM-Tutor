from __future__ import annotations

import pytest
from fastapi.testclient import TestClient
from opentelemetry import trace as otel

from stem_tutor.config import Settings
from stem_tutor.core.tutor import Tutor
from stem_tutor.core.types import DoneEvent, Subject, TokenEvent
from stem_tutor.llm.base import GenerationParams, LLMUnavailableError
from stem_tutor.llm.fake import FakeProvider
from stem_tutor.rag.hybrid import HybridRetriever
from stem_tutor.tools.base import default_registry
from stem_tutor.tracing import Stopwatch, TraceRecord, Tracing


@pytest.fixture
def tutor(settings: Settings, retriever: HybridRetriever, fake_llm: FakeProvider) -> Tutor:
    return Tutor(settings, fake_llm, retriever, default_registry(load_plugins=False))


def trace_of(tutor: Tutor, trace_id: str | None) -> TraceRecord:
    assert trace_id is not None
    record = tutor.tracing.get(trace_id)
    assert record is not None
    return record


def test_generated_answer_is_traced(tutor: Tutor, fake_llm: FakeProvider) -> None:
    result = tutor.ask("Why is phenol acidic?", Subject.CHEM)
    record = trace_of(tutor, result.trace_id)
    assert record.attributes["route"] == "llm"
    assert record.attributes["question"] == "Why is phenol acidic?"
    assert record.attributes["answer"] == result.answer
    assert [s.name for s in record.spans] == ["tools", "retrieve", "llm.generate"]

    tools, retrieve, generate = record.spans
    assert tools.attributes["chosen"] == "none"
    assert retrieve.attributes["sources"][0].startswith("phenol.txt")
    assert "resonance" in " ".join(retrieve.attributes["texts"])
    assert generate.attributes["prompt"] == fake_llm.prompts[-1]
    assert generate.attributes["prompt_version"] == "v1"
    assert generate.attributes["gen_ai.usage.output_tokens"] > 0
    for span in record.spans:
        assert span.start_ms >= 0
        assert span.start_ms + span.duration_ms <= record.duration_ms + 0.1


def test_tool_answer_has_no_generation(tutor: Tutor) -> None:
    record = trace_of(tutor, tutor.ask("Molar mass of H2O?", Subject.CHEM).trace_id)
    assert [s.name for s in record.spans] == ["tools"]
    assert record.spans[0].attributes["chosen"] == "tool:molar_mass"


def test_stopping_early_still_ends_the_trace(tutor: Tutor) -> None:
    events = tutor.stream("Why is phenol acidic?", Subject.CHEM)
    for event in events:
        if isinstance(event, TokenEvent):
            break
    events.close()
    (record,) = tutor.tracing.recent()
    assert record.attributes["route"] == "stopped"
    assert record.spans[-1].name == "llm.generate"
    assert record.spans[-1].attributes["gen_ai.usage.output_tokens"] == 1


def test_a_model_failure_is_recorded(settings: Settings, retriever: HybridRetriever) -> None:
    class Broken(FakeProvider):
        def stream(self, prompt: str, params: GenerationParams):  # type: ignore[no-untyped-def]
            yield "Phenol "
            raise LLMUnavailableError("out of memory")

    tutor = Tutor(settings, Broken(), retriever, default_registry(load_plugins=False))
    record = trace_of(tutor, tutor.ask("Why is phenol acidic?", Subject.CHEM).trace_id)
    assert record.attributes["route"] == "error"
    assert record.spans[-1].attributes["error"] == "out of memory"


def test_tracing_can_be_switched_off(
    settings: Settings, retriever: HybridRetriever, fake_llm: FakeProvider
) -> None:
    off = settings.model_copy(update={"enable_tracing": False})
    tutor = Tutor(off, fake_llm, retriever, default_registry(load_plugins=False))
    *_, done = tutor.stream("Why is phenol acidic?", Subject.CHEM)
    assert isinstance(done, DoneEvent)
    assert done.answer
    assert done.trace_id is None
    assert tutor.tracing.recent() == []


def test_only_the_newest_traces_are_kept() -> None:
    tracing = Tracing(limit=2)
    ids = []
    for _ in range(3):
        trace = tracing.start("t")
        trace.end()
        ids.append(trace.id)
    assert [t.id for t in tracing.recent()] == [ids[2], ids[1]]
    assert tracing.get(str(ids[0])) is None


def test_nothing_is_registered_globally(monkeypatch: pytest.MonkeyPatch) -> None:
    """Otherwise another library, or an OTEL_* variable, could export the traces."""
    monkeypatch.setenv("OTEL_TRACES_EXPORTER", "otlp")
    monkeypatch.setenv("OTEL_TRACES_SAMPLER", "always_off")
    before = otel.get_tracer_provider()
    tracing = Tracing()
    tracing.start("t").end()
    assert otel.get_tracer_provider() is before
    assert len(tracing.recent()) == 1


def test_stopwatch() -> None:
    watch = Stopwatch()
    assert watch.first_ms is None
    assert watch.per_second is None
    watch.tick()
    assert watch.first_ms is not None
    assert watch.per_second is None  # one piece has no rate
    watch._first, watch._last, watch.pieces = 10.0, 12.0, 21
    assert watch.per_second == 10.0


def test_traces_api(client: TestClient) -> None:
    trace_id = client.post(
        "/v1/ask", json={"question": "Why is phenol acidic?", "subject": "chem"}
    ).json()["trace_id"]

    trace = client.get(f"/v1/traces/{trace_id}").json()
    assert [s["name"] for s in trace["spans"]] == ["tools", "retrieve", "llm.generate"]
    (summary,) = client.get("/v1/traces").json()
    assert summary["id"] == trace_id
    assert "spans" not in summary
    assert client.get("/v1/traces/unknown").status_code == 404


def test_streamed_answers_carry_the_trace_id(client: TestClient) -> None:
    body = client.post("/v1/ask/stream", json={"question": "Molar mass of H2O?"}).text
    trace_id = client.get("/v1/traces").json()[0]["id"]
    assert f'"trace_id": "{trace_id}"' in body.split("event: done")[1]
