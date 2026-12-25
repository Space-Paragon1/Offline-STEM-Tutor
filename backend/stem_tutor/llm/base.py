"""The LLM provider interface. Every backend (llama.cpp, Ollama, …) implements it."""

from __future__ import annotations

from collections.abc import Generator
from dataclasses import dataclass, field
from typing import Any, Protocol


@dataclass(frozen=True)
class GenerationParams:
    max_tokens: int = 512
    temperature: float = 0.2
    top_p: float = 0.9
    stop: tuple[str, ...] = field(default_factory=tuple)
    # Constrain the output to JSON matching this schema (llama.cpp grammar, Ollama format).
    json_schema: dict[str, Any] | None = None


class LLMUnavailableError(RuntimeError):
    """The model could not be loaded (missing file, not enough RAM, server down…)."""


class LLMProvider(Protocol):
    name: str

    @property
    def is_ready(self) -> bool:
        """True once the model is loaded and can generate."""
        ...

    @property
    def error(self) -> str | None:
        """Why the model failed to load, if it did."""
        ...

    @property
    def model_name(self) -> str | None:
        """Human-readable name of the model in use, if known."""
        ...

    def load(self) -> None:
        """Load the model. Must be safe to call more than once and from several threads."""
        ...

    def generate(self, prompt: str, params: GenerationParams) -> str:
        """Return the full completion for ``prompt``. Raises :class:`LLMUnavailableError`."""
        ...

    def stream(self, prompt: str, params: GenerationParams) -> Generator[str, None, None]:
        """Yield the completion piece by piece as it is generated.

        Closing the iterator early must stop generation and release the model.
        Raises :class:`LLMUnavailableError`.
        """
        ...
