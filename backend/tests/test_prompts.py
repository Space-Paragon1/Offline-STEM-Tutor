from __future__ import annotations

import pytest

from stem_tutor.core.prompts import CONTEXT_GUARD, ContextBlock, build_prompt
from stem_tutor.core.types import Message, Mode, Role, Subject


def test_subject_selects_system_prompt() -> None:
    assert "Chemistry tutor" in build_prompt(Subject.CHEM, "q", Mode.EXPLAIN)
    assert "Computer Science tutor" in build_prompt(Subject.CS, "q", Mode.EXPLAIN)


@pytest.mark.parametrize(
    ("mode", "marker"),
    [
        (Mode.EXPLAIN, "Mode: EXPLAIN"),
        (Mode.SOCRATIC, "Mode: SOCRATIC"),
        (Mode.HINTS, "Mode: HINTS"),
        (Mode.QUIZ, "Mode: QUIZ"),
    ],
)
def test_mode_instructions(mode: Mode, marker: str) -> None:
    assert marker in build_prompt(Subject.CS, "q", mode)


def test_question_and_tail() -> None:
    prompt = build_prompt(Subject.CS, "  What is a stack?  ", Mode.EXPLAIN)
    assert "<USER_QUESTION>\nWhat is a stack?\n</USER_QUESTION>" in prompt
    assert prompt.endswith("Tutor:")


def test_context_is_numbered_and_guarded() -> None:
    blocks = [ContextBlock("alpha", "a.pdf", 3), ContextBlock("beta", "b.md", 0)]
    prompt = build_prompt(Subject.CS, "q", Mode.EXPLAIN, context=blocks)
    assert "[Source 1] (a.pdf p3)\nalpha" in prompt
    assert "[Source 2] (b.md p0)\nbeta" in prompt
    assert CONTEXT_GUARD in prompt


def test_no_context_placeholder() -> None:
    assert "No external context provided." in build_prompt(Subject.CS, "q", Mode.EXPLAIN)


def test_history_is_truncated_to_recent_turns() -> None:
    history = [Message(Role.USER if i % 2 == 0 else Role.ASSISTANT, f"m{i}") for i in range(10)]
    prompt = build_prompt(Subject.CS, "q", Mode.EXPLAIN, history=history, history_turns=4)
    assert "m5" not in prompt
    assert "Student: m6" in prompt
    assert "Tutor: m9" in prompt


def test_history_disabled() -> None:
    history = [Message(Role.USER, "earlier")]
    prompt = build_prompt(Subject.CS, "q", Mode.EXPLAIN, history=history, history_turns=0)
    assert "CONVERSATION_HISTORY" not in prompt
