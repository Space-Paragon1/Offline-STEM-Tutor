"""Pluggable LLM providers."""

from __future__ import annotations

from stem_tutor.config import Settings
from stem_tutor.llm.base import GenerationParams, LLMProvider, LLMUnavailableError
from stem_tutor.llm.fake import FakeProvider


def create_provider(settings: Settings) -> LLMProvider:
    if settings.llm_provider == "fake":
        return FakeProvider(token_delay=settings.fake_token_delay)
    if settings.llm_provider == "ollama":
        from stem_tutor.llm.ollama import OllamaProvider

        return OllamaProvider(settings.ollama_url, settings.ollama_model)
    from stem_tutor.llm.llama_cpp import LlamaCppProvider

    return LlamaCppProvider(
        model_path=settings.model_path,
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
