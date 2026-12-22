"""Teaching over several turns: the hint ladder and Socratic rounds.

A small model can't be trusted to remember "you have given two hints so far", so
the server keeps count and tells the model exactly what to do next:

* **Hints** climb a fixed ladder, from a nudge to the full solution. Asking for
  another hint moves up one step; trying an answer stays on the same step.
* **Socratic** mode asks questions for a fixed number of rounds, each narrower
  than the last, then gives the answer.

In both, asking for the solution jumps to the last step, and a new problem
starts again at the first. This module only decides the step; it does no I/O.
"""

from __future__ import annotations

import re
from collections.abc import Sequence
from dataclasses import dataclass

from stem_tutor.core.types import Message, Mode, Role


@dataclass(frozen=True)
class Stage:
    label: str
    instruction: str


HINT_LADDER: tuple[Stage, ...] = (
    Stage(
        "Nudge",
        "Point to what the problem is really asking and which information matters. "
        "Do not name the method.",
    ),
    Stage(
        "Key idea",
        "Name the concept, rule or formula that applies and say why. Do not apply it.",
    ),
    Stage(
        "First step",
        "Show how to set up the problem and do only the first step. Leave the rest.",
    ),
    Stage(
        "Almost there",
        "Work through everything except the last step. Do not state the final answer.",
    ),
    Stage("Full solution", "Give the complete worked solution and the final answer."),
)

SOCRATIC_ROUNDS: tuple[Stage, ...] = (
    Stage(
        "Opening question",
        "Ask one open question that finds out what the student already knows about this.",
    ),
    Stage(
        "Guiding question",
        "Say briefly what is right or wrong in the student's reply, then ask one question "
        "that leads to the key idea.",
    ),
    Stage(
        "Narrower question",
        "Say briefly what is right or wrong in the student's reply, then ask one narrow "
        "question whose answer nearly completes the solution.",
    ),
    Stage(
        "Full answer",
        "Give the full answer now, step by step, and connect it to what the student said.",
    ),
)

STAGES: dict[Mode, tuple[Stage, ...]] = {
    Mode.HINTS: HINT_LADDER,
    Mode.SOCRATIC: SOCRATIC_ROUNDS,
}
_ROUTE = {Mode.HINTS: "hint", Mode.SOCRATIC: "socratic"}


@dataclass(frozen=True)
class TutoringState:
    """Where a conversation stands. ``step`` starts at 1."""

    mode: Mode
    topic: str  # the problem being worked on
    step: int
    replying: bool = False  # the student sent an attempt or follow-up, not a request

    @property
    def total(self) -> int:
        return len(STAGES[self.mode])

    @property
    def is_final(self) -> bool:
        return self.step >= self.total

    @property
    def stage(self) -> Stage:
        return STAGES[self.mode][self.step - 1]

    @property
    def route(self) -> str:
        """Shown to the client and saved with the message, e.g. ``hint:2/5``."""
        return f"{_ROUTE[self.mode]}:{self.step}/{self.total}"

    def instructions(self) -> str:
        kind = "HINTS" if self.mode is Mode.HINTS else "SOCRATIC"
        lines = [f"Mode: {kind} (step {self.step} of {self.total}: {self.stage.label})"]
        if self.is_final and self.replying:
            lines.append("- The solution was already given. Answer the student's follow-up.")
        else:
            if self.mode is Mode.HINTS and self.replying:
                lines.append(
                    "- The student replied with an attempt. Say whether it is right and why. "
                    "If it is wrong, help without going further than this step allows."
                )
            lines.append(f"- {self.stage.instruction}")
        if not self.is_final:
            lines.append("- Keep it to 2-4 sentences. Never reveal the final answer.")
        return "\n".join(lines)


# -- reading the student's message ---------------------------------------------
_SOLUTION_RE = re.compile(
    r"\b(?:full|whole|complete|entire|final)\s+(?:solution|answer|working)\b"
    r"|\b(?:show|give|tell)\s+(?:me\s+)?(?:the\s+)?(?:solution|answer)\b"
    r"|\bjust\s+(?:tell|show|give)\b|\bi\s+give\s+up\b|\bgive\s+up\b|\bsolve\s+it\s+for\s+me\b",
    re.IGNORECASE,
)
_MORE_RE = re.compile(
    r"\b(?:another|next|more|one more|second|third|further)\s+(?:hints?|clues?|help|steps?)\b"
    r"|\b(?:hint|clue)\s+(?:please|pls)\b"
    r"|\b(?:i'?m|i am|still|am)\s+(?:still\s+)?(?:stuck|lost|confused)\b"
    r"|\b(?:i\s+)?(?:don'?t|do not)\s+(?:know|understand|get)\b|\bno idea\b|\bidk\b"
    r"|^\s*(?:hint|help|more|next|continue|go on|yes|yes please|ok|okay|another)\s*[.!?]*\s*$",
    re.IGNORECASE,
)
_NEW_PROBLEM_RE = re.compile(
    r"^\s*(?:(?:now|ok|okay|so|and|next|please|can you|could you|help me)[,:]?\s+)*"
    r"(?:what|why|how|when|which|explain|describe|define|solve|find|calculate|compute|balance|"
    r"integrate|differentiate|simplify|factor|expand|evaluate|write|prove|derive|compare)\b",
    re.IGNORECASE,
)
_TOKEN_RE = re.compile(r"[a-z0-9]+")
_COMMON = frozenset(
    [
        "what",
        "why",
        "how",
        "when",
        "which",
        "explain",
        "describe",
        "define",
        "solve",
        "find",
        "calculate",
        "compute",
        "balance",
        "integrate",
        "differentiate",
        "simplify",
        "factor",
        "expand",
        "evaluate",
        "write",
        "prove",
        "derive",
        "compare",
        "the",
        "and",
        "for",
        "with",
        "from",
        "into",
        "that",
        "this",
        "these",
        "those",
        "does",
        "did",
        "are",
        "was",
        "were",
        "can",
        "could",
        "would",
        "should",
        "will",
        "you",
        "your",
        "have",
        "has",
        "had",
        "not",
        "but",
        "about",
        "mean",
        "means",
        "please",
        "now",
        "next",
        "there",
        "here",
        "then",
        "than",
        "its",
        "use",
        "using",
        "get",
        "give",
        "show",
        "tell",
        "help",
        "need",
        "want",
        "know",
        "understand",
        "work",
        "works",
        "between",
        "answer",
        "question",
        "solution",
        "step",
        "hint",
        "right",
        "wrong",
        "same",
    ]
)


def wants_solution(text: str) -> bool:
    return bool(_SOLUTION_RE.search(text))


def wants_more(text: str) -> bool:
    return bool(_MORE_RE.search(text))


def is_new_problem(text: str, context: str) -> bool:
    """Does ``text`` start a new problem, or continue the one in ``context``?

    It must be phrased as a question or task and bring in something new: no words in
    common with the current problem, or a formula or set of numbers not seen there.
    """
    if not _NEW_PROBLEM_RE.match(text):
        return False
    tokens = set(_TOKEN_RE.findall(text.lower()))
    seen = set(_TOKEN_RE.findall(context.lower()))
    numbers = {t for t in tokens if t.isdigit()}
    formulas = {t for t in tokens if not t.isdigit() and re.search(r"\d", t)}
    if formulas - seen or len(numbers - seen) >= 2:
        return True
    words = {t for t in tokens if t.isalpha() and len(t) >= 3} - _COMMON
    return bool(words) and not words & seen


def advance(
    mode: Mode, text: str, state: TutoringState | None, history: Sequence[Message] = ()
) -> TutoringState | None:
    """The state for answering ``text``, or ``None`` in modes without steps."""
    if mode not in STAGES:
        return None
    last = len(STAGES[mode])
    if state is None or state.mode is not mode:
        # Switching modes part-way: "another hint" is about the last real question.
        topic = text
        if wants_solution(text) or wants_more(text):
            earlier = (m.content for m in reversed(history) if m.role is Role.USER)
            topic = next((q for q in earlier if not (wants_solution(q) or wants_more(q))), text)
        final = topic != text and wants_solution(text)
        return TutoringState(mode, topic, last if final else 1)

    tutor_said = next((m.content for m in reversed(history) if m.role is Role.ASSISTANT), "")
    if wants_solution(text):
        return TutoringState(mode, state.topic, last)
    if wants_more(text):
        return TutoringState(mode, state.topic, min(state.step + 1, last), replying=state.is_final)
    if is_new_problem(text, f"{state.topic} {tutor_said}"):
        return TutoringState(mode, text, 1)
    if mode is Mode.SOCRATIC:  # every reply is one round
        return TutoringState(mode, state.topic, min(state.step + 1, last), replying=state.is_final)
    return TutoringState(mode, state.topic, state.step, replying=True)


def replay(mode: Mode, history: Sequence[Message]) -> TutoringState | None:
    """Work out the state from past messages, for clients that keep their own history."""
    state: TutoringState | None = None
    for i, message in enumerate(history):
        if message.role is Role.USER:
            state = advance(mode, message.content, state, history[:i])
    return state
