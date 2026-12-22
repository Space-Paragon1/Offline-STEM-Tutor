"""OllamaProvider against a tiny in-process HTTP server that mimics Ollama's API."""

from __future__ import annotations

import json
import threading
from collections.abc import Iterator
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from typing import Any, ClassVar

import pytest

from stem_tutor.llm.base import GenerationParams, LLMUnavailableError
from stem_tutor.llm.ollama import OllamaProvider


class FakeOllama(BaseHTTPRequestHandler):
    models: ClassVar[list[str]] = ["phi3:mini"]
    requests: ClassVar[list[dict[str, Any]]] = []

    def log_message(self, *args: Any) -> None:  # keep test output quiet
        pass

    def do_GET(self) -> None:
        assert self.path == "/api/tags"
        self._json({"models": [{"name": m} for m in self.models]})

    def do_POST(self) -> None:
        assert self.path == "/api/chat"
        body = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
        type(self).requests.append(body)
        self.send_response(200)
        self.send_header("Content-Type", "application/x-ndjson")
        self.end_headers()
        for piece in ["Recursion ", "is ", "self-reference."]:
            self.wfile.write(
                json.dumps({"message": {"content": piece}, "done": False}).encode() + b"\n"
            )
        self.wfile.write(json.dumps({"message": {"content": ""}, "done": True}).encode() + b"\n")

    def _json(self, data: Any) -> None:
        raw = json.dumps(data).encode()
        self.send_response(200)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(raw)))
        self.end_headers()
        self.wfile.write(raw)


@pytest.fixture
def ollama_url() -> Iterator[str]:
    FakeOllama.requests = []
    FakeOllama.models = ["phi3:mini"]
    server = ThreadingHTTPServer(("127.0.0.1", 0), FakeOllama)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    yield f"http://127.0.0.1:{server.server_address[1]}"
    server.shutdown()


PARAMS = GenerationParams(max_tokens=50, temperature=0.1, top_p=0.8, stop=("</s>",))


def test_streams_tokens(ollama_url: str) -> None:
    llm = OllamaProvider(ollama_url, "phi3:mini")
    assert list(llm.stream("prompt", PARAMS)) == ["Recursion ", "is ", "self-reference."]
    assert llm.is_ready
    assert llm.model_name == "phi3:mini"

    sent = FakeOllama.requests[-1]
    assert sent["model"] == "phi3:mini"
    assert sent["messages"] == [{"role": "user", "content": "prompt"}]
    assert sent["options"] == {
        "num_predict": 50,
        "temperature": 0.1,
        "top_p": 0.8,
        "stop": ["</s>"],
    }


def test_json_schema_becomes_format(ollama_url: str) -> None:
    llm = OllamaProvider(ollama_url, "phi3:mini")
    llm.generate("p", PARAMS)
    assert "format" not in FakeOllama.requests[-1]
    llm.generate("p", GenerationParams(json_schema={"type": "object"}))
    assert FakeOllama.requests[-1]["format"] == {"type": "object"}


def test_generate_joins(ollama_url: str) -> None:
    llm = OllamaProvider(ollama_url, "phi3:mini")
    assert llm.generate("p", PARAMS) == "Recursion is self-reference."


def test_bare_name_matches_latest_tag(ollama_url: str) -> None:
    FakeOllama.models = ["llama3:latest"]
    llm = OllamaProvider(ollama_url, "llama3")
    llm.load()
    assert llm.is_ready


def test_missing_model(ollama_url: str) -> None:
    llm = OllamaProvider(ollama_url, "llama3")
    llm.load()
    assert not llm.is_ready
    assert llm.error is not None
    assert "ollama pull llama3" in llm.error
    with pytest.raises(LLMUnavailableError):
        list(llm.stream("p", PARAMS))


def test_server_down() -> None:
    llm = OllamaProvider("http://127.0.0.1:9", "phi3:mini", timeout=1)
    llm.load()
    assert not llm.is_ready
    assert "Is it running?" in (llm.error or "")
