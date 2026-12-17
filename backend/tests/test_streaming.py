from __future__ import annotations

import json
import threading
from collections.abc import Generator
from typing import Any

from fastapi.testclient import TestClient

from stem_tutor.config import Settings
from stem_tutor.core.tutor import Tutor
from stem_tutor.core.types import DoneEvent, ErrorEvent, StartEvent, Subject, TokenEvent
from stem_tutor.llm.base import GenerationParams, LLMUnavailableError
from stem_tutor.llm.fake import FakeProvider
from stem_tutor.rag.hybrid import HybridRetriever
from stem_tutor.tools.base import default_registry


def parse_sse(text: str) -> list[tuple[str, dict[str, Any]]]:
    events = []
    for block in text.strip().split("\n\n"):
        lines = dict(line.split(": ", 1) for line in block.splitlines())
        events.append((lines["event"], json.loads(lines["data"])))
    return events


def make_tutor(settings: Settings, retriever: HybridRetriever, llm: Any) -> Tutor:
    return Tutor(settings, llm, retriever, default_registry(load_plugins=False))


class TestTutorStream:
    def test_llm_event_order(self, settings: Settings, retriever: HybridRetriever) -> None:
        tutor = make_tutor(settings, retriever, FakeProvider(reply="  Hello there world"))
        events = list(tutor.stream("why is phenol acidic", Subject.CHEM))
        assert isinstance(events[0], StartEvent)
        assert events[0].route == "llm"
        assert events[0].citations
        tokens = [e.text for e in events if isinstance(e, TokenEvent)]
        assert tokens[0] == "Hello "  # leading whitespace stripped from the first token
        assert "".join(tokens) == "Hello there world"
        done = events[-1]
        assert isinstance(done, DoneEvent)
        assert done.answer == "Hello there world"

    def test_tool_answers_stream_as_one_token(
        self, settings: Settings, retriever: HybridRetriever
    ) -> None:
        events = list(
            make_tutor(settings, retriever, FakeProvider()).stream(
                "molar mass of H2O", Subject.CHEM
            )
        )
        assert [type(e) for e in events] == [StartEvent, TokenEvent, DoneEvent]
        assert events[0].route == "tool:molar_mass"  # type: ignore[union-attr]

    def test_failure_mid_stream(self, settings: Settings, retriever: HybridRetriever) -> None:
        class Flaky(FakeProvider):
            def stream(self, prompt: str, params: GenerationParams) -> Generator[str, None, None]:
                yield "Partial "
                raise LLMUnavailableError("out of memory")

        events = list(make_tutor(settings, retriever, Flaky()).stream("explain stacks"))
        assert any(isinstance(e, ErrorEvent) for e in events)
        done = events[-1]
        assert isinstance(done, DoneEvent)
        assert done.route == "error"
        assert done.answer.startswith("Partial")
        assert "out of memory" in done.answer

    def test_closing_early_releases_the_model(
        self, settings: Settings, retriever: HybridRetriever
    ) -> None:
        released = threading.Event()

        class Tracking(FakeProvider):
            def stream(self, prompt: str, params: GenerationParams) -> Generator[str, None, None]:
                try:
                    yield from ("a ", "b ", "c ", "d ")
                finally:
                    released.set()

        stream = make_tutor(settings, retriever, Tracking()).stream("explain queues")
        next(stream)  # start
        next(stream)  # first token
        stream.close()
        assert released.is_set()


class TestStreamEndpoint:
    def test_streams_events(self, client: TestClient) -> None:
        with client.stream(
            "POST", "/v1/ask/stream", json={"question": "Why is phenol acidic?", "subject": "chem"}
        ) as r:
            assert r.status_code == 200
            assert r.headers["content-type"].startswith("text/event-stream")
            events = parse_sse(r.read().decode())

        names = [name for name, _ in events]
        assert names[0] == "start"
        assert names[-1] == "done"
        assert names.count("token") > 1  # really streamed, not one blob
        start, done = events[0][1], events[-1][1]
        assert start["citations"][0]["source"] == "phenol.txt"
        text = "".join(d["text"] for n, d in events if n == "token")
        assert text == done["answer"] == "[fake model] You asked: Why is phenol acidic?"

    def test_tool_route(self, client: TestClient) -> None:
        r = client.post(
            "/v1/ask/stream", json={"question": "molar mass of NaCl", "subject": "chem"}
        )
        events = parse_sse(r.text)
        assert events[0][1]["route"] == "tool:molar_mass"
        assert "58.440" in events[-1][1]["answer"]

    def test_validation_happens_before_streaming(self, client: TestClient) -> None:
        assert client.post("/v1/ask/stream", json={"question": ""}).status_code == 422
        missing = {"question": "hi", "conversation_id": "nope"}
        assert client.post("/v1/ask/stream", json=missing).status_code == 404

    def test_saves_to_conversation(self, client: TestClient) -> None:
        conv = client.post("/v1/conversations", json={"subject": "chem"}).json()
        r = client.post(
            "/v1/ask/stream",
            json={
                "question": "Why is phenol acidic?",
                "subject": "chem",
                "conversation_id": conv["id"],
            },
        )
        assert parse_sse(r.text)[-1][1]["conversation_id"] == conv["id"]
        detail = client.get(f"/v1/conversations/{conv['id']}").json()
        assert [m["role"] for m in detail["messages"]] == ["user", "assistant"]
        assert detail["messages"][1]["citations"][0]["source"] == "phenol.txt"
        assert detail["title"] == "Why is phenol acidic?"
