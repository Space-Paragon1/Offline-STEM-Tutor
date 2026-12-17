"""The LLM provider interface. Every backend (llama.cpp, Ollama, …) implements it."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Protocol


@dataclass(frozen=True)
class GenerationParams:
    max_tokens: int = 350
    temperature: float = 0.2
    top_p: float = 0.9
    stop: tuple[str, ...] = field(default_factory=tuple)


class LLMUnavailableError(RuntimeError):
    """The model could not be loaded (missing file, not enough RAM, missing package)."""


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

    def load(self) -> None:
        """Load the model. Must be safe to call more than once."""
        ...

    def generate(self, prompt: str, params: GenerationParams) -> str:
        """Return the completion for ``prompt``. Raises :class:`LLMUnavailableError`."""
        ...
