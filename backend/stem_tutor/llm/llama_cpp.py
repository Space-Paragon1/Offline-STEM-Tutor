"""llama.cpp provider (CPU inference of GGUF models)."""

from __future__ import annotations

import json
import logging
import os
import threading
from collections.abc import Generator
from pathlib import Path
from typing import Any

from stem_tutor.llm.base import GenerationParams, LLMUnavailableError
from stem_tutor.llm.chat import to_messages

log = logging.getLogger(__name__)


class LlamaCppProvider:
    """Wraps ``llama_cpp.Llama``.

    ``Llama`` objects are not thread-safe, and FastAPI runs sync endpoints in a
    thread pool, so generation is serialised with a lock. Loading is lazy and
    happens at most once.
    """

    name = "llama_cpp"

    def __init__(
        self,
        model_path: Path,
        n_ctx: int = 2048,
        n_threads: int | None = None,
        n_batch: int = 64,
    ) -> None:
        self.model_path = Path(model_path)
        self.n_ctx = n_ctx
        self.n_threads = n_threads or max(1, (os.cpu_count() or 4) // 2)
        self.n_batch = n_batch
        self._llm: Any = None
        self._error: str | None = None
        self._lock = threading.Lock()
        self._switching = False

    @property
    def is_ready(self) -> bool:
        return self._llm is not None and not self._switching

    @property
    def error(self) -> str | None:
        return None if self._switching else self._error

    @property
    def needs_download(self) -> bool:
        """Whether the only thing missing is a model file."""
        return self.error is not None and not self.model_path.exists()

    @property
    def model_name(self) -> str | None:
        return self.model_path.name

    def use(self, model_path: Path) -> threading.Thread:
        """Switch to another model file.

        Returns at once: the old model finishes any answer it is writing, is
        released, and the new one loads in the returned background thread.
        """
        self.model_path = Path(model_path)
        self._switching = True

        def swap() -> None:
            with self._lock:
                self._llm = None  # frees the old model's memory before loading the next
                self._error = None
                self._switching = False
            self.load()

        thread = threading.Thread(target=swap, name="llm-switcher", daemon=True)
        thread.start()
        return thread

    def load(self) -> None:
        with self._lock:
            if self._llm is not None or self._error is not None:
                return
            if not self.model_path.exists():
                self._error = f"Model file not found at {self.model_path}"
                log.warning(self._error)
                return
            try:
                # Disabling the CPU repack buffer saves ~1.3 GB RAM in llama-cpp-python 0.3.x.
                os.environ.setdefault("GGML_CPU_REPACK", "0")
                from llama_cpp import Llama

                log.info("Loading %s (n_ctx=%d)", self.model_path.name, self.n_ctx)
                self._llm = Llama(
                    model_path=str(self.model_path),
                    n_ctx=self.n_ctx,
                    n_threads=self.n_threads,
                    n_batch=self.n_batch,
                    n_gpu_layers=0,
                    verbose=False,
                )
            except ImportError:
                self._error = "llama-cpp-python isn't installed. Run: pip install 'stem-tutor[llm]'"
                log.error(self._error)
            except Exception as e:
                self._error = f"Failed to load model: {e!r}"
                log.exception("Failed to load model")

    @staticmethod
    def _grammar(schema: dict[str, Any]) -> Any:
        from llama_cpp import LlamaGrammar

        return LlamaGrammar.from_json_schema(json.dumps(schema), verbose=False)

    def generate(self, prompt: str, params: GenerationParams) -> str:
        return "".join(self.stream(prompt, params)).strip()

    def stream(self, prompt: str, params: GenerationParams) -> Generator[str, None, None]:
        self.load()
        if self._llm is None:
            raise LLMUnavailableError(self._error or "Model not loaded")
        grammar = self._grammar(params.json_schema) if params.json_schema is not None else None
        # The lock is held for the whole generation. If the caller closes this
        # iterator early (client disconnected, user pressed Stop), GeneratorExit
        # unwinds through the ``with`` and frees the model for the next request.
        with self._lock:
            for chunk in self._llm.create_chat_completion(
                messages=to_messages(prompt),
                max_tokens=params.max_tokens,
                temperature=params.temperature,
                top_p=params.top_p,
                stop=list(params.stop),
                stream=True,
                grammar=grammar,
            ):
                # The first and last chunks carry only the role and the finish reason.
                if text := chunk["choices"][0]["delta"].get("content"):
                    yield text
