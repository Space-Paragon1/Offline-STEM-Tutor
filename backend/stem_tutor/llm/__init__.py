"""Pluggable LLM providers."""

from __future__ import annotations

from pathlib import Path

from stem_tutor.config import Settings
from stem_tutor.llm.base import GenerationParams, LLMProvider, LLMUnavailableError
from stem_tutor.llm.fake import FakeProvider
from stem_tutor.llm.selection import ModelSelection


def create_provider(settings: Settings) -> LLMProvider:
    """The configured provider, using the model picked in the UI if there is one.

    A model set explicitly with an environment variable wins over that choice.
    """
    selection = ModelSelection(settings.model_selection_path)
    if settings.llm_provider == "fake":
        return FakeProvider(token_delay=settings.fake_token_delay)
    if settings.llm_provider == "ollama":
        from stem_tutor.llm.ollama import OllamaProvider

        model = settings.ollama_model
        if "ollama_model" not in settings.model_fields_set:
            model = selection.get("ollama") or model
        return OllamaProvider(settings.ollama_url, model)
    from stem_tutor.llm.llama_cpp import LlamaCppProvider

    model_path = settings.model_path
    chosen = selection.get("llama_cpp")
    if chosen and "model_path" not in settings.model_fields_set:
        candidate = settings.models_dir / Path(chosen).name
        if candidate.is_file():
            model_path = candidate
    return LlamaCppProvider(
        model_path=model_path,
        n_ctx=settings.n_ctx,
        n_threads=settings.n_threads,
        n_batch=settings.n_batch,
    )


__all__ = [
    "FakeProvider",
    "GenerationParams",
    "LLMProvider",
    "LLMUnavailableError",
    "create_provider",
]
