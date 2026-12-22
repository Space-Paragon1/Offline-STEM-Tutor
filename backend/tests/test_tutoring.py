"""The hint ladder and Socratic rounds."""

from __future__ import annotations

import pytest
from fastapi.testclient import TestClient

from stem_tutor.config import Settings
from stem_tutor.core.tutor import Tutor
from stem_tutor.core.tutoring import (
    HINT_LADDER,
    SOCRATIC_ROUNDS,
    TutoringState,
    advance,
    is_new_problem,
    replay,
    wants_more,
    wants_solution,
)
from stem_tutor.core.types import Message, Mode, Role, Subject
from stem_tutor.llm.fake import FakeProvider
from stem_tutor.rag.hybrid import HybridRetriever
from stem_tutor.tools.base import default_registry

TOPIC = "Why does recursion need a base case?"


def hint(step: int, topic: str = TOPIC) -> TutoringState:
    return TutoringState(Mode.HINTS, topic, step)


class TestReadingTheStudent:
    @pytest.mark.parametrize(
        "text",
        ["Show me the full solution", "just tell me", "I give up", "What is the final answer?",
         "give me the answer please"],
    )  # fmt: skip
    def test_solution(self, text: str) -> None:
        assert wants_solution(text)

    @pytest.mark.parametrize(
        "text",
        ["another hint", "Next hint please", "I'm stuck", "I don't know", "hint", "idk", "yes",
         "can I have one more clue?", "I am still confused"],
    )  # fmt: skip
    def test_more(self, text: str) -> None:
        assert wants_more(text)
        assert not wants_solution(text)

    @pytest.mark.parametrize(
        "text", ["Is it because it never stops?", "x = 3", "the answer is 4", "why does it stop?"]
    )
    def test_attempts_are_neither(self, text: str) -> None:
        assert not wants_more(text)
        assert not wants_solution(text)

    @pytest.mark.parametrize(
        ("text", "context", "new"),
        [
            ("What is a hash table?", TOPIC, True),
            ("Solve 3x + 1 = 7", "Solve 2x + 1 = 5", True),
            ("What is the molar mass of CO2?", "What is the molar mass of H2O?", True),
            ("What is the molarity of 5 g NaCl in 200 mL?",
             "What is the molarity of 10 g NaCl in 500 mL?", True),
            ("Why does the base case stop it?", TOPIC, False),
            ("What do you mean?", TOPIC, False),
            ("Because it would never end", TOPIC, False),
            ("a hash table", TOPIC, False),
        ],
    )  # fmt: skip
    def test_new_problem(self, text: str, context: str, new: bool) -> None:
        assert is_new_problem(text, context) is new


class TestLadder:
    def test_climbs_to_the_solution(self) -> None:
        state = advance(Mode.HINTS, TOPIC, None)
        labels = []
        for _ in range(6):
            assert state is not None
            assert state.topic == TOPIC
            labels.append(state.stage.label)
            state = advance(Mode.HINTS, "another hint", state)
        assert labels == [s.label for s in HINT_LADDER] + ["Full solution"]

    def test_an_attempt_stays_on_the_step(self) -> None:
        state = advance(Mode.HINTS, "Is it because it never stops?", hint(2))
        assert state == TutoringState(Mode.HINTS, TOPIC, 2, replying=True)
        assert state is not None
        assert "attempt" in state.instructions()
        assert "Never reveal the final answer" in state.instructions()

    def test_asking_for_the_solution_jumps(self) -> None:
        state = advance(Mode.HINTS, "I give up", hint(1))
        assert state == hint(5)
        assert state is not None
        assert "Never reveal" not in state.instructions()

    def test_new_problem_restarts(self) -> None:
        assert advance(Mode.HINTS, "What is a hash table?", hint(4)) == hint(
            1, "What is a hash table?"
        )

    def test_words_from_the_last_hint_are_not_new(self) -> None:
        history = [Message(Role.USER, TOPIC), Message(Role.ASSISTANT, "Think of the call stack.")]
        state = advance(Mode.HINTS, "What is the call stack?", hint(1), history)
        assert state is not None
        assert state.topic == TOPIC

    def test_socratic_counts_every_reply(self) -> None:
        state = advance(Mode.SOCRATIC, TOPIC, None)
        steps = []
        for reply in ("it stops it", "the stack fills up", "no more calls", "thanks"):
            assert state is not None
            steps.append((state.step, state.replying))
            state = advance(Mode.SOCRATIC, reply, state)
        assert steps == [(1, False), (2, False), (3, False), (4, False)]
        assert state is not None
        assert (state.step, state.replying) == (len(SOCRATIC_ROUNDS), True)

    def test_switching_modes_keeps_the_question(self) -> None:
        history = [Message(Role.USER, TOPIC), Message(Role.ASSISTANT, "Because…")]
        assert advance(Mode.HINTS, "give me a hint please", None, history) == hint(1)
        assert advance(Mode.HINTS, "another hint", TutoringState(Mode.SOCRATIC, "x", 3), history)
        assert advance(Mode.HINTS, "show me the solution", None, history) == hint(5)

    def test_other_modes_have_no_steps(self) -> None:
        assert advance(Mode.EXPLAIN, TOPIC, hint(2)) is None
        assert replay(Mode.QUIZ, [Message(Role.USER, TOPIC)]) is None

    def test_replay(self) -> None:
        history = [
            Message(Role.USER, TOPIC),
            Message(Role.ASSISTANT, "h1"),
            Message(Role.USER, "another hint"),
            Message(Role.ASSISTANT, "h2"),
        ]
        assert replay(Mode.HINTS, history) == hint(2)


class TestWithTheTutor:
    MASS = "What is the molar mass of H2O?"

    @pytest.fixture
    def tutor(
        self, settings: Settings, retriever: HybridRetriever, fake_llm: FakeProvider
    ) -> Tutor:
        return Tutor(settings, fake_llm, retriever, default_registry(load_plugins=False))

    def test_the_exact_answer_guides_the_hint_but_is_not_shown(
        self, tutor: Tutor, fake_llm: FakeProvider
    ) -> None:
        a = tutor.ask(self.MASS, Subject.CHEM, Mode.HINTS)
        assert a.route == "hint:1/5"
        assert "18.0" not in a.answer
        prompt = fake_llm.prompts[-1]
        assert "<REFERENCE_SOLUTION>" in prompt
        assert "18.0" in prompt
        assert "do not reveal" in prompt
        assert "Direct answer" not in prompt  # the Explain answer format

    def test_the_last_step_is_the_exact_answer(self, tutor: Tutor) -> None:
        first = tutor.ask(self.MASS, Subject.CHEM, Mode.HINTS)
        last = tutor.ask(
            "show me the full solution", Subject.CHEM, Mode.HINTS, tutoring=first.tutoring
        )
        assert last.route == "tool:molar_mass"
        assert "18.0" in last.answer

    def test_follow_up_keeps_the_problem_in_the_prompt(
        self, tutor: Tutor, fake_llm: FakeProvider
    ) -> None:
        first = tutor.ask(TOPIC, Subject.CS, Mode.HINTS)
        second = tutor.ask("another hint", Subject.CS, Mode.HINTS, tutoring=first.tutoring)
        assert second.route == "hint:2/5"
        assert f"<PROBLEM>\n{TOPIC}\n</PROBLEM>" in fake_llm.prompts[-1]
        assert second.citations[0].source == "recursion.md"  # still searches for the problem

    def test_without_a_model(
        self, settings: Settings, retriever: HybridRetriever, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        monkeypatch.setattr(FakeProvider, "is_ready", False)
        tutor = Tutor(settings, FakeProvider(), retriever, default_registry(load_plugins=False))
        first = tutor.ask(self.MASS, Subject.CHEM, Mode.HINTS)
        assert first.route == "error"
        assert "18.0" not in first.answer
        again = tutor.ask("another hint", Subject.CHEM, Mode.HINTS, tutoring=first.tutoring)
        assert again.tutoring == first.tutoring  # no hint was given, so none is used up
        full = tutor.ask("full solution", Subject.CHEM, Mode.HINTS, tutoring=again.tutoring)
        assert full.route == "tool:molar_mass"


class TestOverHTTP:
    def ask(self, client: TestClient, conv: str, question: str, mode: str = "hints") -> str:
        body = {"question": question, "mode": mode, "conversation_id": conv}
        return str(client.post("/v1/ask", json=body).json()["route"])

    def test_the_server_keeps_count(self, client: TestClient) -> None:
        conv = client.post("/v1/conversations", json={"mode": "hints"}).json()["id"]
        assert self.ask(client, conv, TOPIC) == "hint:1/5"
        assert self.ask(client, conv, "another hint") == "hint:2/5"
        assert self.ask(client, conv, "is it because it never stops?") == "hint:2/5"
        # The streaming endpoint shares the count, and the step is saved with the message.
        body = {"question": "another hint", "mode": "hints", "conversation_id": conv}
        assert '"route": "hint:3/5"' in client.post("/v1/ask/stream", json=body).text
        messages = client.get(f"/v1/conversations/{conv}").json()["messages"]
        assert messages[-1]["route"] == "hint:3/5"
        # Leaving the mode forgets the step.
        assert self.ask(client, conv, "What is a stack?", "explain") == "llm"
        assert self.ask(client, conv, "What is a stack?") == "hint:1/5"

    def test_client_side_history(self, client: TestClient) -> None:
        body = {
            "question": "another hint",
            "mode": "hints",
            "history": [
                {"role": "user", "content": TOPIC},
                {"role": "assistant", "content": "Think about when it stops."},
            ],
        }
        assert client.post("/v1/ask", json=body).json()["route"] == "hint:2/5"
