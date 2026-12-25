from __future__ import annotations

import pytest

from stem_tutor.config import Settings
from stem_tutor.core.citing import add_citations, best_source, strip_citations
from stem_tutor.core.tutor import Tutor
from stem_tutor.core.types import Message, Mode, Role, Subject
from stem_tutor.llm.fake import FakeProvider
from stem_tutor.rag.hybrid import HybridRetriever
from stem_tutor.tools.base import ToolRegistry

STACK = "A stack is last in, first out. pop removes the item that was added most recently."
QUEUE = "Items join at the back of a queue and leave from the front. Printers use queues."
POP = "The pop operation removes the most recently added item."
JOIN = "Items join at the back and leave from the front."


def test_marks_the_sentence_a_source_backs() -> None:
    answer = f"{POP} Think of a pile of plates."
    assert add_citations(answer, [QUEUE, STACK]) == f"{POP} [Source 2] Think of a pile of plates."


def test_a_run_of_sentences_from_one_source_is_marked_once() -> None:
    first = "A stack is a last in, first out list."
    assert add_citations(f"{first} {POP}", [STACK]) == f"{first} {POP} [Source 1]"
    assert add_citations(f"{POP} {JOIN}", [STACK, QUEUE]) == f"{POP} [Source 1] {JOIN} [Source 2]"


def test_lists_and_bold_text() -> None:
    answer = f"1. **Pop:** {POP}\n2. {JOIN}"
    assert (
        add_citations(answer, [STACK, QUEUE])
        == f"1. **Pop:** {POP} [Source 1]\n2. {JOIN} [Source 2]"
    )


def test_a_list_items_number_is_not_a_claim() -> None:
    assert add_citations(f"12. {POP}", [STACK]) == f"12. {POP} [Source 1]"


@pytest.mark.parametrize(
    "answer",
    [
        f"```python\n# {POP}\n```",
        f"# {POP}",
        f"| {POP} | x |",
        f"$$\n{POP}\n$$",
        "Does pop remove the most recently added item?",
        "Pop removes it.",  # too short to be sure
        "",
    ],
)
def test_left_alone(answer: str) -> None:
    assert add_citations(answer, [STACK]) == answer


def test_never_splits_inside_code_or_math() -> None:
    answer = "Call `s.pop(). Then` on it, and $a. b$ is math, e.g. this one."
    assert add_citations(answer, [STACK]) == answer


def test_what_a_source_does_not_say() -> None:
    source = "Raising the pressure favours the side with fewer gas molecules at 300 K."
    assert best_source("Higher pressure favours the side with fewer gas molecules.", [source]) == 1
    for wrong in (
        "Raising the pressure favours the side with more gas molecules.",
        "Raising the pressure never favours the side with fewer gas molecules.",
        "Raising the pressure favours the side with fewer gas molecules at 500 K.",
    ):
        assert best_source(wrong, [source]) is None


@pytest.mark.parametrize(
    ("sentence", "backed"),
    [
        ("A weak acid only partly ionises in water.", True),
        ("A weak acid ionises completely in water.", False),
        ("In water, a strong acid ionises completely, whereas a weak acid does so partly.", True),
        ("A strong acid ionises only partly in water.", False),
        # The "not" belongs to another clause of the source.
        ("Litmus shows which acid is present by its colour.", True),
        ("Litmus does not show which acid is present by its colour.", False),
    ],
)
def test_which_thing_is_said_of_which(sentence: str, backed: bool) -> None:
    source = (
        "A strong acid ionises completely in water, while a weak acid ionises only partly. "
        "Litmus shows which acid is present by its colour, but not how strong it is."
    )
    assert (best_source(sentence, [source]) == 1) is backed


def test_repeating_the_question_is_not_evidence() -> None:
    source = "Phenol is a weak acid in water."
    question = "Why is phenol a weak acid in water?"
    assert best_source("Phenol is a weak acid in water.", [source], question) is None
    assert best_source("Phenol is a weak acid in water.", [source]) == 1


BUFFERS = (
    "A buffer is a mixture of a weak acid and its conjugate base. It resists changes in pH "
    "because the acid neutralises added base and the conjugate base neutralises added acid."
)
ADDED = "A little strong acid is added to a buffer. What happens to the pH?"


@pytest.mark.parametrize(
    ("sentence", "backed"),
    [
        ("The weak acid reacts with the buffer, and the pH changes.", False),
        ("A buffer is a mixture of a weak acid and its conjugate base.", True),
        ("Remember that a buffer is a mixture of a weak acid and its conjugate base.", True),
    ],
)
def test_a_sentence_with_little_new_must_match_completely(sentence: str, backed: bool) -> None:
    assert best_source(sentence, [BUFFERS], ADDED) == (1 if backed else None)


@pytest.mark.parametrize("copied", ["[Source N]", "[Source N] (stacks.md p0)"])
def test_the_prompts_placeholder_is_removed(copied: str) -> None:
    assert add_citations(f"It is 6.\n\n{copied}", ["Something else."]) == "It is 6."
    assert add_citations(f"It is 6 {copied} here.", []) == "It is 6 here."


@pytest.mark.parametrize("label", [" (chain-rule.md p0)", "(notes.pdf#page-2)"])
def test_the_prompts_label_for_a_passage_is_removed(label: str) -> None:
    assert add_citations(f"It is 24. [Source 1]{label}", ["x"]) == "It is 24. [Source 1]"
    assert add_citations("Use f(x) [Source 1] (see above).", ["x"]).endswith("(see above).")


def test_the_models_own_citations_are_kept_if_the_source_exists() -> None:
    assert (
        add_citations(f"A. [Source 1] B. [Source 7] {POP}", [STACK]) == f"A. [Source 1] B.  {POP}"
    )
    assert add_citations("Both [Source 1, 9].", [STACK]) == "Both [Source 1]."


def test_strip_citations() -> None:
    assert strip_citations("One. [Source 1] Two [Sources 1 and 2].") == "One. Two."


# -- in the tutor --------------------------------------------------------------------


@pytest.fixture
def reply(retriever: HybridRetriever) -> str:
    """A sentence straight from the library, so that a source backs it."""
    chunk = retriever.retrieve("phenol acidic", 1, 10, Subject.CHEM)[0].chunk
    return chunk.text.split(". ")[0].rstrip(".") + "."


def test_answers_are_cited(settings: Settings, retriever: HybridRetriever, reply: str) -> None:
    question = "Tell me about phenol"

    def ask(s: Settings, mode: Mode = Mode.EXPLAIN) -> str:
        tutor = Tutor(s, FakeProvider(reply=reply), retriever, ToolRegistry())
        return tutor.ask(question, Subject.CHEM, mode).answer

    assert "[Source " in ask(settings)
    assert "[Source " not in ask(settings, Mode.QUIZ)
    assert ask(settings.model_copy(update={"cite_sources": False})) == reply


def test_old_citations_are_not_sent_back(settings: Settings, retriever: HybridRetriever) -> None:
    prompts: list[str] = []

    class Recorder(FakeProvider):
        def stream(self, prompt, params):  # type: ignore[no-untyped-def]
            prompts.append(prompt)
            return super().stream(prompt, params)

    history = [
        Message(Role.USER, "What is phenol?"),
        Message(Role.ASSISTANT, "An alcohol on a ring. [Source 3]"),
    ]
    Tutor(settings, Recorder(), retriever, ToolRegistry()).ask(
        "Why is it acidic?", Subject.CHEM, history=history
    )
    assert "An alcohol on a ring." in prompts[0]
    assert "ring. [Source 3]" not in prompts[0]
