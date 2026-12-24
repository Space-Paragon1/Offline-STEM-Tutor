"""Domain types shared across the tutor."""

from __future__ import annotations

from dataclasses import dataclass, field
from enum import Enum
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from stem_tutor.core.tutoring import TutoringState


class Subject(str, Enum):
    CS = "cs"
    CHEM = "chem"
    MATH = "math"
    PHYSICS = "physics"

    @property
    def label(self) -> str:
        return {
            "cs": "Computer Science",
            "chem": "Chemistry",
            "math": "Math",
            "physics": "Physics",
        }[self.value]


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

    ``route`` says what produced the answer: ``"tool:<name>"``, ``"llm"``,
    ``"hint:2/5"`` or ``"socratic:1/4"`` (the model, on that step),
    ``"refused"`` (a dangerous request) or ``"error"``. It is returned to
    the client so the UI (and evals) can tell deterministic answers apart from
    generated ones.
    """

    answer: str
    route: str
    citations: list[Citation] = field(default_factory=list)
    latency_ms: float = 0.0
    trace_id: str | None = None
    tutoring: TutoringState | None = None
    suggested_subject: Subject | None = None  # whose tools can answer this exactly


# ---------------------------------------------------------------------------
# Streaming events, emitted by Tutor.stream() in this order:
#   StartEvent → TokenEvent* → [ErrorEvent] → DoneEvent
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class StartEvent:
    route: str
    citations: list[Citation]
    tutoring: TutoringState | None = None  # to pass back in with the next question
    suggested_subject: Subject | None = None  # whose tools can answer this exactly


@dataclass(frozen=True)
class TokenEvent:
    text: str


@dataclass(frozen=True)
class ErrorEvent:
    message: str


@dataclass(frozen=True)
class DoneEvent:
    answer: str
    route: str
    latency_ms: float
    trace_id: str | None = None  # see stem_tutor.tracing


TutorEvent = StartEvent | TokenEvent | ErrorEvent | DoneEvent
