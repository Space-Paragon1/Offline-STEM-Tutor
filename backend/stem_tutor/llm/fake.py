"""A deterministic stand-in for a real model.

Used by the test suite and CI, and handy for UI work on machines without a
GGUF model. Select it with ``STEM_TUTOR_LLM_PROVIDER=fake``.
"""

from __future__ import annotations

import re

from stem_tutor.llm.base import GenerationParams

_QUESTION_RE = re.compile(r"<USER_QUESTION>\s*(.*?)\s*</USER_QUESTION>", re.DOTALL)


class FakeProvider:
    name = "fake"

    def __init__(self, reply: str | None = None) -> None:
        self.reply = reply
        self.prompts: list[str] = []

    @property
    def is_ready(self) -> bool:
        return True

    @property
    def error(self) -> str | None:
        return None

    def load(self) -> None:
        return None

    def generate(self, prompt: str, params: GenerationParams) -> str:
        self.prompts.append(prompt)
        if self.reply is not None:
            return self.reply
        m = _QUESTION_RE.search(prompt)
        question = m.group(1) if m else ""
        return f"[fake model] You asked: {question}"
