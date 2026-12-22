"""A deterministic stand-in for a real model.

Used by the test suite and CI, and handy for UI work on machines without a
GGUF model. Select it with ``STEM_TUTOR_LLM_PROVIDER=fake``.
"""

from __future__ import annotations

import re
import time
from collections.abc import Generator, Sequence

from stem_tutor.llm.base import GenerationParams

_QUESTION_RE = re.compile(r"<USER_QUESTION>\s*(.*?)\s*</USER_QUESTION>", re.DOTALL)
_PIECE_RE = re.compile(r"\S+\s*|\s+")


class FakeProvider:
    """Echoes the question back. ``token_delay`` (seconds) simulates generation speed."""

    name = "fake"

    def __init__(
        self,
        reply: str | None = None,
        token_delay: float = 0.0,
        json_replies: Sequence[str] = (),
    ) -> None:
        self.reply = reply
        # Replies to schema-constrained requests (tool choices), in order. When they run
        # out, the answer is "no tool".
        self.json_replies = list(json_replies)
        self.json_prompts: list[str] = []
        self.token_delay = token_delay
        self.prompts: list[str] = []

    @property
    def is_ready(self) -> bool:
        return True

    @property
    def error(self) -> str | None:
        return None

    @property
    def model_name(self) -> str | None:
        return "fake"

    def load(self) -> None:
        return None

    def _reply_for(self, prompt: str) -> str:
        self.prompts.append(prompt)
        if self.reply is not None:
            return self.reply
        m = _QUESTION_RE.search(prompt)
        question = m.group(1) if m else ""
        return f"[fake model] You asked: {question}"

    def generate(self, prompt: str, params: GenerationParams) -> str:
        if params.json_schema is not None:
            self.json_prompts.append(prompt)
            return self.json_replies.pop(0) if self.json_replies else '{"tool": "none"}'
        return self._reply_for(prompt)

    def stream(self, prompt: str, params: GenerationParams) -> Generator[str, None, None]:
        for piece in _PIECE_RE.findall(self._reply_for(prompt)):
            if self.token_delay:
                time.sleep(self.token_delay)
            yield piece
