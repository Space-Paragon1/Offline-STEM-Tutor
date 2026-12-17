"""The tutor pipeline: tools first, then retrieval-augmented generation."""

from __future__ import annotations

import logging
import time
from collections.abc import Sequence

from stem_tutor.config import Settings
from stem_tutor.core.prompts import STOP_SEQUENCES, ContextBlock, build_prompt
from stem_tutor.core.types import Citation, Message, Mode, Subject, TutorAnswer
from stem_tutor.llm.base import GenerationParams, LLMProvider, LLMUnavailableError
from stem_tutor.rag.hybrid import HybridRetriever
from stem_tutor.tools.base import ToolRegistry

log = logging.getLogger(__name__)


class Tutor:
    """Answers one question.

    1. **Tools.** If a registered tool matches, it answers deterministically.
    2. **Retrieval.** Otherwise the hybrid retriever finds relevant chunks.
    3. **Generation.** The LLM answers using the chunks and recent history.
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

    def ask(
        self,
        question: str,
        subject: Subject = Subject.CS,
        mode: Mode = Mode.EXPLAIN,
        history: Sequence[Message] = (),
    ) -> TutorAnswer:
        start = time.perf_counter()
        answer = self._answer(question.strip(), subject, mode, history)
        answer.latency_ms = round((time.perf_counter() - start) * 1000, 1)
        log.info(
            "subject=%s mode=%s route=%s latency_ms=%.1f",
            subject.value,
            mode.value,
            answer.route,
            answer.latency_ms,
        )
        return answer

    def _answer(
        self, question: str, subject: Subject, mode: Mode, history: Sequence[Message]
    ) -> TutorAnswer:
        if not question:
            return TutorAnswer("Please type a question.", route="error")

        tool = self.tools.find(question, subject)
        if tool is not None:
            try:
                return TutorAnswer(tool.run(question).answer, route=f"tool:{tool.name}")
            except ValueError as e:
                return TutorAnswer(str(e), route=f"tool:{tool.name}")

        s = self.settings
        hits = self.retriever.retrieve(question, s.retrieval_top_k, s.retrieval_candidates)
        context = [
            ContextBlock(h.chunk.text[: s.max_context_chars], h.chunk.source, h.chunk.page)
            for h in hits
        ]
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

        prompt = build_prompt(subject, question, mode, context, history, s.history_turns)
        params = GenerationParams(
            max_tokens=s.max_tokens,
            temperature=s.temperature,
            top_p=s.top_p,
            stop=STOP_SEQUENCES,
        )
        try:
            text = self.llm.generate(prompt, params)
        except LLMUnavailableError as e:
            return TutorAnswer(
                f"The language model isn't available, so I can only use my built-in tools "
                f"right now.\n\nReason: `{e}`\n\nCheck `/v1/health` for details.",
                route="error",
                citations=citations,
            )
        return TutorAnswer(text, route="llm", citations=citations)
