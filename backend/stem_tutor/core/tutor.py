"""The tutor pipeline: tools first, then retrieval-augmented generation."""

from __future__ import annotations

import logging
import time
from collections.abc import Generator, Sequence
from contextlib import closing
from dataclasses import dataclass

from stem_tutor.config import Settings
from stem_tutor.core.prompts import STOP_SEQUENCES, ContextBlock, build_prompt
from stem_tutor.core.tool_calling import ToolCaller, describe_choice, looks_computable
from stem_tutor.core.tutoring import TutoringState, advance, replay
from stem_tutor.core.types import (
    Citation,
    DoneEvent,
    ErrorEvent,
    Message,
    Mode,
    StartEvent,
    Subject,
    TokenEvent,
    TutorAnswer,
    TutorEvent,
)
from stem_tutor.llm.base import GenerationParams, LLMProvider, LLMUnavailableError
from stem_tutor.rag.hybrid import HybridRetriever
from stem_tutor.tools.base import StructuredTool, ToolRegistry

log = logging.getLogger(__name__)

MAX_REFERENCE_CHARS = 1200  # of a tool's worked solution, in Hints and Socratic prompts


@dataclass(frozen=True)
class _Generation:
    """A question that needs the LLM: the prompt to send and the sources behind it."""

    prompt: str
    citations: list[Citation]


class Tutor:
    """Answers one question.

    1. **Tools.** If a registered tool fits, it answers deterministically. Keyword
       rules pick the tool, then the model (see :mod:`stem_tutor.core.tool_calling`).
    2. **Retrieval.** Otherwise the hybrid retriever finds relevant chunks.
    3. **Generation.** The LLM answers using the chunks and recent history.

    :meth:`stream` yields the answer as it is produced; :meth:`ask` waits for
    the whole answer. Both go through the same code path.
    """

    def __init__(
        self,
        settings: Settings,
        llm: LLMProvider,
        retriever: HybridRetriever,
        tools: ToolRegistry,
    ) -> None:
        self.settings = settings
        self.llm = llm
        self.retriever = retriever
        self.tools = tools
        self.tool_caller = ToolCaller(llm, tools)

    # -- public API ----------------------------------------------------------
    def stream(
        self,
        question: str,
        subject: Subject = Subject.CS,
        mode: Mode = Mode.EXPLAIN,
        history: Sequence[Message] = (),
        tutoring: TutoringState | None = None,
    ) -> Generator[TutorEvent, None, None]:
        """Yield ``StartEvent``, then ``TokenEvent``s, then ``DoneEvent``.

        ``tutoring`` is the state from the previous ``StartEvent`` in Hints and
        Socratic mode. Without it, the step is worked out from ``history``.

        Closing the iterator early (e.g. the user pressed Stop) stops generation
        and releases the model.
        """
        start = time.perf_counter()

        def elapsed() -> float:
            return round((time.perf_counter() - start) * 1000, 1)

        question = question.strip()
        state = advance(mode, question, tutoring or replay(mode, history), history)
        plan = self._plan(question, subject, mode, history, state)

        if isinstance(plan, TutorAnswer):  # answered without the LLM
            if plan.route == "error" and state and tutoring and tutoring.topic == state.topic:
                state = tutoring  # no hint was given, so don't use one up
            yield StartEvent(plan.route, plan.citations, state)
            yield TokenEvent(plan.answer)
            done = DoneEvent(plan.answer, plan.route, elapsed())
            self._log(subject, mode, done)
            yield done
            return

        route = state.route if state else "llm"
        yield StartEvent(route, plan.citations, state)
        parts: list[str] = []
        try:
            with closing(self.llm.stream(plan.prompt, self._params())) as pieces:
                for piece in pieces:
                    if not parts:
                        piece = piece.lstrip()  # models often start with a space or newline
                        if not piece:
                            continue
                    parts.append(piece)
                    yield TokenEvent(piece)
        except LLMUnavailableError as e:
            route = "error"
            message = f"Generation stopped: {e}"
            parts.append(("\n\n" if parts else "") + message)
            yield ErrorEvent(message)

        done = DoneEvent("".join(parts).strip(), route, elapsed())
        self._log(subject, mode, done)
        yield done

    def ask(
        self,
        question: str,
        subject: Subject = Subject.CS,
        mode: Mode = Mode.EXPLAIN,
        history: Sequence[Message] = (),
        tutoring: TutoringState | None = None,
    ) -> TutorAnswer:
        """Answer in one go (the non-streaming form of :meth:`stream`)."""
        start = StartEvent("", [])
        for event in self.stream(question, subject, mode, history, tutoring):
            if isinstance(event, StartEvent):
                start = event
            elif isinstance(event, DoneEvent):
                return TutorAnswer(
                    event.answer, event.route, start.citations, event.latency_ms, start.tutoring
                )
        raise RuntimeError("Tutor.stream ended without a DoneEvent")  # pragma: no cover

    # -- internals -----------------------------------------------------------
    def _plan(
        self,
        question: str,
        subject: Subject,
        mode: Mode,
        history: Sequence[Message],
        state: TutoringState | None,
    ) -> TutorAnswer | _Generation:
        if not question:
            return TutorAnswer("Please type a question.", route="error")

        reference: TutorAnswer | None = None
        if state is None:
            answer = self._tool_answer(question, subject, mode, history)
            if answer is not None:
                return answer
        else:
            # A tool's exact answer would give the game away, so it only guides the
            # model until the student reaches the last step.
            reference = self._reference(state.topic, subject)
            if reference is not None and state.is_final and not state.replying:
                return reference

        s = self.settings
        search = question
        if state is not None and state.topic != question:
            search = f"{state.topic} {question}"
        hits = self.retriever.retrieve(search, s.retrieval_top_k, s.retrieval_candidates, subject)
        citations = [
            Citation(
                source=h.chunk.source,
                page=h.chunk.page,
                chunk_id=h.chunk.id,
                snippet=h.chunk.text[:240],
                score=round(h.score, 5),
            )
            for h in hits
        ]

        self.llm.load()  # waits if the background loader is still reading the model
        if not self.llm.is_ready:
            if reference is not None:
                return TutorAnswer(
                    "Hints and guiding questions need the language model, which isn't "
                    "available right now. I do have the exact worked answer: ask for "
                    'the "full solution" when you want to see it.',
                    route="error",
                )
            return TutorAnswer(
                "The language model isn't available, so I can only use my built-in tools "
                f"right now.\n\nReason: `{self.llm.error}`\n\nCheck `/v1/health` for details.",
                route="error",
                citations=citations,
            )

        context = [
            ContextBlock(h.chunk.text[: s.max_context_chars], h.chunk.source, h.chunk.page)
            for h in hits
        ]
        prompt = build_prompt(
            subject,
            question,
            mode,
            context,
            history,
            s.history_turns,
            tutoring=state,
            reference=reference.answer[:MAX_REFERENCE_CHARS] if reference else None,
        )
        return _Generation(prompt, citations)

    def _reference(self, topic: str, subject: Subject) -> TutorAnswer | None:
        """A tool's complete answer to the problem being worked on, if one fits."""
        tool = self.tools.find(topic, subject)
        if tool is None:
            return None
        try:
            result = tool.run(topic)
        except ValueError:
            return None
        if not result.data and isinstance(tool, StructuredTool):
            return None  # it asked for more information
        return TutorAnswer(result.answer, route=f"tool:{tool.name}")

    def _tool_answer(
        self, question: str, subject: Subject, mode: Mode, history: Sequence[Message]
    ) -> TutorAnswer | None:
        """Answer with a tool, chosen by keyword rules, by the model, or both.

        In the default "hybrid" routing, a keyword match that gets an answer wins,
        because it costs nothing. The model is asked when no rule matched, or when
        one did but couldn't find what it needs ("molar mass of table salt").
        """
        routing = self.settings.tool_routing
        if routing == "model":
            chosen = self._model_choice(question, subject, mode, history)
            if chosen is not None:
                return chosen

        incomplete: TutorAnswer | None = None
        tool = self.tools.find(question, subject)
        if tool is not None:
            route = f"tool:{tool.name}"
            try:
                result = tool.run(question)
            except ValueError as e:
                incomplete = TutorAnswer(str(e), route=route)
            else:
                answer = TutorAnswer(result.answer, route=route)
                # A built-in tool that asks for more information returns no data.
                if result.data or not isinstance(tool, StructuredTool):
                    return answer
                incomplete = answer

        if routing == "hybrid" and (incomplete is not None or looks_computable(question)):
            chosen = self._model_choice(question, subject, mode, history)
            if chosen is not None:
                return chosen
        return incomplete

    def _model_choice(
        self, question: str, subject: Subject, mode: Mode, history: Sequence[Message]
    ) -> TutorAnswer | None:
        if mode is not Mode.EXPLAIN:  # hints and quizzes shouldn't jump to the answer
            return None
        self.llm.load()
        if not self.llm.is_ready:
            return None
        choice = self.tool_caller.choose(question, subject, history)
        if choice is None:
            return None
        log.info("The model chose %s", choice.tool)
        return TutorAnswer(
            f"{describe_choice(choice)}\n\n{choice.result.answer}", route=f"tool:{choice.tool}"
        )

    def _params(self) -> GenerationParams:
        s = self.settings
        return GenerationParams(
            max_tokens=s.max_tokens,
            temperature=s.temperature,
            top_p=s.top_p,
            stop=STOP_SEQUENCES,
        )

    @staticmethod
    def _log(subject: Subject, mode: Mode, done: DoneEvent) -> None:
        log.info(
            "subject=%s mode=%s route=%s latency_ms=%.1f",
            subject.value,
            mode.value,
            done.route,
            done.latency_ms,
        )
