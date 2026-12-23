"""The tutor pipeline: tools first, then retrieval-augmented generation."""

from __future__ import annotations

import logging
import time
from collections.abc import Generator, Sequence
from contextlib import closing
from dataclasses import dataclass, replace

from stem_tutor.config import Settings
from stem_tutor.core.citing import add_citations, strip_citations
from stem_tutor.core.prompts import STOP_SEQUENCES, ContextBlock, build_prompt
from stem_tutor.core.safety import REFUSAL, is_dangerous
from stem_tutor.core.tool_calling import (
    ToolCaller,
    asks_for_explanation,
    describe_choice,
    looks_computable,
)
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
from stem_tutor.tracing import ActiveTrace, Stopwatch, Tracing

log = logging.getLogger(__name__)

MAX_REFERENCE_CHARS = 1200  # of a tool's worked solution, in Hints and Socratic prompts


@dataclass(frozen=True)
class _Generation:
    """A question that needs the LLM: the prompt to send and the sources behind it."""

    prompt: str
    citations: list[Citation]
    passages: list[str]  # the text behind each citation, as the model saw it
    suggested_subject: Subject | None = None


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
        self.tracing = Tracing(settings.enable_tracing)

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

        ``DoneEvent.answer`` is the final text. It can differ from the tokens put
        together, because sources are matched to sentences once the answer is complete.

        ``tutoring`` is the state from the previous ``StartEvent`` in Hints and
        Socratic mode. Without it, the step is worked out from ``history``.

        Closing the iterator early (e.g. the user pressed Stop) stops generation
        and releases the model.
        """
        trace = self.tracing.start("tutor.answer")
        try:
            yield from self._stream(question.strip(), subject, mode, history, tutoring, trace)
        finally:  # also when the caller stops early
            trace.end()

    def _stream(
        self,
        question: str,
        subject: Subject,
        mode: Mode,
        history: Sequence[Message],
        tutoring: TutoringState | None,
        trace: ActiveTrace,
    ) -> Generator[TutorEvent, None, None]:
        start = time.perf_counter()

        def finish(answer: str, route: str) -> DoneEvent:
            latency = round((time.perf_counter() - start) * 1000, 1)
            trace.set(route=route, answer=answer)
            log.info(
                "subject=%s mode=%s route=%s latency_ms=%.1f",
                subject.value,
                mode.value,
                route,
                latency,
            )
            return DoneEvent(answer, route, latency, trace.id)

        # "stopped" is replaced when the answer finishes.
        trace.set(question=question, subject=subject.value, mode=mode.value, route="stopped")
        if is_dangerous(question, history):
            yield StartEvent("refused", [], tutoring)
            yield TokenEvent(REFUSAL)
            yield finish(REFUSAL, "refused")
            return

        state = advance(mode, question, tutoring or replay(mode, history), history)
        plan = self._plan(question, subject, mode, history, state, trace)

        if isinstance(plan, TutorAnswer):  # answered without the LLM
            if plan.route == "error" and state and tutoring and tutoring.topic == state.topic:
                state = tutoring  # no hint was given, so don't use one up
            yield StartEvent(plan.route, plan.citations, state, plan.suggested_subject)
            yield TokenEvent(plan.answer)
            yield finish(plan.answer, plan.route)
            return

        route = state.route if state else "llm"
        yield StartEvent(route, plan.citations, state, plan.suggested_subject)
        parts: list[str] = []
        watch = Stopwatch()
        with trace.span(
            "llm.generate",
            **{
                "gen_ai.request.model": self.llm.model_name or self.llm.name,
                "gen_ai.request.temperature": self.settings.temperature,
                "prompt_version": self.settings.prompt_version,
                "prompt": plan.prompt,
            },
        ) as span:
            try:
                with closing(self.llm.stream(plan.prompt, self._params())) as pieces:
                    for piece in pieces:
                        watch.tick()
                        if not parts:
                            piece = piece.lstrip()  # models often start with a space or newline
                            if not piece:
                                continue
                        parts.append(piece)
                        yield TokenEvent(piece)
            except LLMUnavailableError as e:
                route = "error"
                message = f"Generation stopped: {e}"
                span.set_attribute("error", str(e))
                parts.append(("\n\n" if parts else "") + message)
                yield ErrorEvent(message)
            finally:
                span.set_attribute("gen_ai.usage.output_tokens", watch.pieces)
                if watch.first_ms is not None:
                    span.set_attribute("time_to_first_token_ms", watch.first_ms)
                if watch.per_second is not None:
                    span.set_attribute("tokens_per_second", watch.per_second)

        answer = "".join(parts).strip()
        if self.settings.cite_sources and route != "error" and mode is not Mode.QUIZ:
            answer = add_citations(answer, plan.passages, question)
        yield finish(answer, route)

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
                    event.answer,
                    event.route,
                    start.citations,
                    event.latency_ms,
                    event.trace_id,
                    start.tutoring,
                    start.suggested_subject,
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
        trace: ActiveTrace,
    ) -> TutorAnswer | _Generation:
        if not question:
            return TutorAnswer("Please type a question.", route="error")

        reference: TutorAnswer | None = None
        if state is None:
            with trace.span("tools", routing=self.settings.tool_routing) as span:
                answer = self.tool_answer(question, subject, mode, history)
                span.set_attribute("chosen", answer.route if answer else "none")
            if answer is not None:
                return answer
        else:
            # A tool's exact answer would give the game away, so it only guides the
            # model until the student reaches the last step.
            reference = self._reference(state.topic, subject)
            if reference is not None and state.is_final and not state.replying:
                return reference

        other = None
        if mode is not Mode.QUIZ and (state is None or state.topic == question):
            other = self.other_subject(question, subject)

        s = self.settings
        search = question
        if state is not None and state.topic != question:
            search = f"{state.topic} {question}"
        with trace.span("retrieve", query=search) as span:
            hits = self.retriever.retrieve(
                search, s.retrieval_top_k, s.retrieval_candidates, subject
            )
            span.set_attributes(
                {
                    "sources": [f"{h.chunk.source} p{h.chunk.page}" for h in hits],
                    "scores": [round(h.score, 5) for h in hits],
                    "found_by": ["+".join(h.retrievers) for h in hits],
                    "texts": [h.chunk.text for h in hits],
                }
            )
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
            if other is not None:
                message = (
                    f"This looks like a {other.label} question, and my {other.label} tools can "
                    f"work it out. Switch to **{other.label}** and ask again."
                )
            else:
                message = self._no_model_message()
            return TutorAnswer(message, route="error", citations=citations, suggested_subject=other)

        context = [
            ContextBlock(h.chunk.text[: s.max_context_chars], h.chunk.source, h.chunk.page)
            for h in hits
        ]
        prompt = build_prompt(
            subject,
            question,
            mode,
            context,
            [replace(m, content=strip_citations(m.content)) for m in history],
            s.history_turns,
            tutoring=state,
            reference=reference.answer[:MAX_REFERENCE_CHARS] if reference else None,
            version=s.prompt_version,
        )
        return _Generation(prompt, citations, [block.text for block in context], other)

    def _no_model_message(self) -> str:
        message = (
            "This question needs a language model, and there isn't one ready. "
            "My exact tools and practice questions still work."
        )
        if self.settings.classroom:
            return f"{message}\n\nPlease tell your teacher."
        if getattr(self.llm, "needs_download", False):
            return f"{message}\n\nTo get explanations and hints, download a model under **Models**."
        return f"{message}\n\nReason: {self.llm.error}"

    def other_subject(self, question: str, subject: Subject) -> Subject | None:
        """The subject to switch to, if one of its tools can answer this and ours can't.

        The tool is run, because a keyword alone ("solve", "balance") proves little.
        """
        if asks_for_explanation(question) or self.tools.find(question, subject) is not None:
            return None
        for tool in self.tools:
            if not tool.subjects or subject in tool.subjects or not tool.matches(question):
                continue
            try:
                result = tool.run(question)
            except ValueError:
                continue
            if result.data or not isinstance(tool, StructuredTool):
                return next(s for s in Subject if s in tool.subjects)
        return None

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

    def tool_answer(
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
            # "Give me a formula" is no answer to "What does molar mass mean?", or to
            # "Quiz me on molar mass": leave those to the notes and the model.
            if incomplete and (mode is Mode.QUIZ or asks_for_explanation(question)):
                return None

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
