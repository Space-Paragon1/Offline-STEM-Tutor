"""Models must get a chat message, not text to continue."""

from __future__ import annotations

import sys
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import pytest

from stem_tutor.core.prompts import build_prompt
from stem_tutor.core.types import Mode, Subject
from stem_tutor.llm.base import GenerationParams
from stem_tutor.llm.chat import to_messages
from stem_tutor.llm.llama_cpp import LlamaCppProvider


def test_the_prompt_becomes_one_user_message() -> None:
    prompt = build_prompt(Subject.CS, "What is a stack?", Mode.EXPLAIN)
    (message,) = to_messages(prompt)
    assert message["role"] == "user"
    assert "offline Computer Science tutor" in message["content"]
    assert message["content"].endswith("What is a stack?\n</USER_QUESTION>")


def test_only_the_closing_cue_is_removed() -> None:
    assert to_messages("a\n\nJSON:")[0]["content"] == "a"
    assert to_messages("Tutor: hi\n\nb")[0]["content"] == "Tutor: hi\n\nb"


def test_llama_cpp_uses_the_chat_template(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    calls: list[dict[str, Any]] = []

    class Llama:
        def __init__(self, **_: Any) -> None: ...

        def create_chat_completion(self, **kwargs: Any) -> Any:
            calls.append(kwargs)
            for delta in ({"role": "assistant"}, {"content": "A "}, {"content": "stack"}, {}):
                yield {"choices": [{"delta": delta}]}

    monkeypatch.setitem(sys.modules, "llama_cpp", SimpleNamespace(Llama=Llama))  # type: ignore[arg-type]
    model = tmp_path / "m.gguf"
    model.write_bytes(b"GGUF")
    params = GenerationParams(max_tokens=9, stop=("</s>",))
    assert list(LlamaCppProvider(model).stream("q\n\nTutor:", params)) == ["A ", "stack"]
    (call,) = calls
    assert call["messages"] == [{"role": "user", "content": "q"}]
    assert (call["max_tokens"], call["stop"], call["stream"]) == (9, ["</s>"], True)
