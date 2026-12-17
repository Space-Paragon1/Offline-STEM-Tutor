"""Domain types shared across the tutor."""

from __future__ import annotations

from dataclasses import dataclass, field
from enum import Enum


class Subject(str, Enum):
    CS = "cs"
    CHEM = "chem"


class Mode(str, Enum):
    EXPLAIN = "explain"
    SOCRATIC = "socratic"
    HINTS = "hints"
    QUIZ = "quiz"


class Role(str, Enum):
    USER = "user"
    ASSISTANT = "assistant"


@dataclass(frozen=True)
class Message:
    role: Role
    content: str


@dataclass(frozen=True)
class Citation:
    source: str
    page: int
    chunk_id: str
    snippet: str
    score: float = 0.0


@dataclass
class TutorAnswer:
    """The result of answering one question.

    ``route`` says what produced the answer: ``"tool:<name>"``, ``"llm"``, or
    ``"error"``. It is returned to the client so the UI (and evals) can tell
    deterministic answers apart from generated ones.
    """

    answer: str
    route: str
    citations: list[Citation] = field(default_factory=list)
    latency_ms: float = 0.0
