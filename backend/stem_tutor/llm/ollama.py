"""Ollama provider: talks to a local Ollama server over its HTTP API.

Uses only the standard library, so no extra dependency is needed. Start Ollama,
pull a model (``ollama pull phi3:mini``), then run the tutor with
``STEM_TUTOR_LLM_PROVIDER=ollama STEM_TUTOR_OLLAMA_MODEL=phi3:mini``.
"""

from __future__ import annotations

import json
import logging
import threading
import urllib.error
import urllib.request
from collections.abc import Generator
from typing import Any

from stem_tutor.llm.base import GenerationParams, LLMUnavailableError
from stem_tutor.llm.chat import to_messages

log = logging.getLogger(__name__)


class OllamaProvider:
    name = "ollama"

    def __init__(self, base_url: str, model: str, timeout: float = 120.0) -> None:
        self.base_url = base_url.rstrip("/")
        self.model = model
        self.timeout = timeout
        self._ready = False
        self._error: str | None = None
        self._lock = threading.Lock()

    @property
    def is_ready(self) -> bool:
        return self._ready

    @property
    def error(self) -> str | None:
        return self._error

    @property
    def model_name(self) -> str | None:
        return self.model

    def _request(self, path: str, payload: dict[str, Any] | None = None) -> Any:
        data = json.dumps(payload).encode() if payload is not None else None
        req = urllib.request.Request(
            f"{self.base_url}{path}",
            data=data,
            headers={"Content-Type": "application/json"},
            method="POST" if data is not None else "GET",
        )
        return urllib.request.urlopen(req, timeout=self.timeout)

    def available_models(self) -> list[str]:
        with self._request("/api/tags") as resp:
            body = json.load(resp)
        return [m["name"] for m in body.get("models", [])]

    def use(self, model: str) -> None:
        """Switch to another model that Ollama already has."""
        with self._lock:
            self.model, self._ready, self._error = model, False, None
        self.load()

    def load(self) -> None:
        """Check the server is up and has the model. Retries on each call until it succeeds."""
        with self._lock:
            if self._ready:
                return
            try:
                models = self.available_models()
            except (urllib.error.URLError, OSError) as e:
                self._error = f"Can't reach Ollama at {self.base_url} ({e}). Is it running?"
                log.warning(self._error)
                return
            wanted = {self.model, f"{self.model}:latest"}
            if not wanted & set(models):
                self._error = (
                    f"Ollama has no model {self.model!r}. Run: ollama pull {self.model}"
                    + (f" (installed: {', '.join(models)})" if models else "")
                )
                log.warning(self._error)
                return
            self._ready, self._error = True, None
            log.info("Using Ollama model %s at %s", self.model, self.base_url)

    def generate(self, prompt: str, params: GenerationParams) -> str:
        return "".join(self.stream(prompt, params)).strip()

    def stream(self, prompt: str, params: GenerationParams) -> Generator[str, None, None]:
        self.load()
        if not self._ready:
            raise LLMUnavailableError(self._error or "Ollama is not ready")
        payload: dict[str, Any] = {
            "model": self.model,
            "messages": to_messages(prompt),
            "stream": True,
            "options": {
                "num_predict": params.max_tokens,
                "temperature": params.temperature,
                "top_p": params.top_p,
                "stop": list(params.stop),
            },
        }
        if params.json_schema is not None:
            payload["format"] = params.json_schema
        try:
            resp = self._request("/api/chat", payload)
        except (urllib.error.URLError, OSError) as e:
            self._ready = False
            raise LLMUnavailableError(f"Ollama request failed: {e}") from e
        # Closing the response (when this generator is closed) cancels generation server-side.
        with resp:
            for line in resp:
                if not line.strip():
                    continue
                chunk = json.loads(line)
                if chunk.get("error"):
                    raise LLMUnavailableError(f"Ollama error: {chunk['error']}")
                if text := chunk.get("message", {}).get("content"):
                    yield text
                if chunk.get("done"):
                    break
