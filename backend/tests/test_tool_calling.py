from __future__ import annotations

import json
from typing import Any

import pytest

from stem_tutor.config import Settings
from stem_tutor.core.tool_calling import (
    ToolCaller,
    build_tool_prompt,
    choice_schema,
    looks_computable,
    ungrounded,
)
from stem_tutor.core.tutor import Tutor
from stem_tutor.core.types import Message, Mode, Role, Subject
from stem_tutor.llm.fake import FakeProvider
from stem_tutor.rag.hybrid import HybridRetriever
from stem_tutor.tools.base import default_registry

REGISTRY = default_registry(load_plugins=False)


def call(tool: str, **arguments: Any) -> str:
    return json.dumps({"tool": tool, "arguments": arguments})


def make_tutor(
    settings: Settings, retriever: HybridRetriever, *replies: str, routing: str = "hybrid"
) -> tuple[Tutor, FakeProvider]:
    llm = FakeProvider(reply="A normal answer.", json_replies=replies)
    configured = settings.model_copy(update={"tool_routing": routing})
    return Tutor(configured, llm, retriever, REGISTRY), llm


class TestHybridRouting:
    def test_model_handles_wording_the_rules_miss(
        self, settings: Settings, retriever: HybridRetriever
    ) -> None:
        tutor, llm = make_tutor(settings, retriever, call("molar_mass", formula="NaCl"))
        answer = tutor.ask("How heavy is one mole of table salt?", Subject.CHEM)
        assert answer.route == "tool:molar_mass"
        assert "58.44" in answer.answer
        assert answer.answer.startswith("*I read this as **molar mass** with formula `NaCl`.*")
        assert llm.prompts == []  # no free-text generation

    def test_keyword_match_never_asks_the_model(
        self, settings: Settings, retriever: HybridRetriever
    ) -> None:
        tutor, llm = make_tutor(settings, retriever)
        assert tutor.ask("molar mass of NaCl", Subject.CHEM).route == "tool:molar_mass"
        assert llm.json_prompts == []

    def test_model_completes_a_keyword_match_that_lacks_input(
        self, settings: Settings, retriever: HybridRetriever
    ) -> None:
        question = "What is the molar mass of table salt?"
        tutor, _ = make_tutor(settings, retriever, call("molar_mass", formula="NaCl"))
        assert "58.44" in tutor.ask(question, Subject.CHEM).answer
        # If the model can't either, the tool's own request for a formula stands.
        tutor, _ = make_tutor(settings, retriever)
        answer = tutor.ask(question, Subject.CHEM)
        assert answer.route == "tool:molar_mass"
        assert "formula" in answer.answer

    def test_conceptual_question_skips_the_extra_call(
        self, settings: Settings, retriever: HybridRetriever
    ) -> None:
        tutor, llm = make_tutor(settings, retriever)
        assert tutor.ask("Explain recursion").route == "llm"
        assert llm.json_prompts == []

    def test_no_tool_falls_through_to_a_normal_answer(
        self, settings: Settings, retriever: HybridRetriever
    ) -> None:
        tutor, llm = make_tutor(settings, retriever, '{"tool": "none"}')
        assert tutor.ask("Why is 7 a prime number?").answer == "A normal answer."
        assert len(llm.json_prompts) == 1

    @pytest.mark.parametrize("mode", [Mode.SOCRATIC, Mode.HINTS, Mode.QUIZ])
    def test_teaching_modes_do_not_jump_to_the_answer(
        self, settings: Settings, retriever: HybridRetriever, mode: Mode
    ) -> None:
        tutor, llm = make_tutor(settings, retriever, call("molar_mass", formula="NaCl"))
        answer = tutor.ask("How heavy is one mole of table salt?", Subject.CHEM, mode)
        assert not answer.route.startswith("tool:")
        assert llm.json_prompts == []


class TestOtherRouting:
    def test_keywords_only(self, settings: Settings, retriever: HybridRetriever) -> None:
        tutor, llm = make_tutor(settings, retriever, routing="keywords")
        assert tutor.ask("How heavy is one mole of table salt?", Subject.CHEM).route == "llm"
        assert llm.json_prompts == []

    def test_model_first_with_keyword_fallback(
        self, settings: Settings, retriever: HybridRetriever
    ) -> None:
        tutor, llm = make_tutor(settings, retriever, "not json", routing="model")
        assert tutor.ask("molar mass of NaCl", Subject.CHEM).route == "tool:molar_mass"
        assert len(llm.json_prompts) == 1


class TestChecks:
    def choose(
        self, question: str, *replies: str, history: tuple[Message, ...] = ()
    ) -> tuple[Any, FakeProvider]:
        llm = FakeProvider(json_replies=replies)
        return ToolCaller(llm, REGISTRY).choose(question, Subject.CHEM, history), llm

    def test_made_up_numbers_are_rejected(self) -> None:
        reply = call("molarity", moles=0.5, volume=500, volume_unit="mL")
        choice, _ = self.choose("What concentration does 0.5 mol of NaCl give?", reply)
        assert choice is None

    def test_numbers_may_come_from_the_conversation(self) -> None:
        history = (Message(Role.USER, "I dissolved 0.5 mol of NaCl"),)
        reply = call("molarity", moles=0.5, volume=250, volume_unit="mL")
        choice, _ = self.choose("How concentrated is it in 250 mL?", reply, history=history)
        assert choice.result.data["molarity"] == 2

    def test_invalid_arguments_get_one_retry_with_the_reason(self) -> None:
        good = call("molarity", moles=0.5, volume=250)
        choice, llm = self.choose("0.5 mol in 250 mL?", call("molarity", moles=0.5), good)
        assert choice.result.data["molarity"] == 2
        assert "volume: Field required" in llm.json_prompts[1]
        choice, llm = self.choose("0.5 mol?", *[call("molarity", moles=0.5)] * 3)
        assert choice is None
        assert len(llm.json_prompts) == 2

    def test_nulls_mean_not_given(self) -> None:
        reply = call("molarity", moles=0.5, volume=250, mass_g=None, formula=None)
        assert self.choose("0.5 mol in 250 mL?", reply)[0] is not None

    @pytest.mark.parametrize(
        "reply",
        [
            "",
            "{broken",
            "[]",
            '{"tool": "rm"}',
            '{"tool": "complexity", "arguments": {"algorithm": "quicksort"}}',  # not chemistry
            '{"tool": "balance_equation", "arguments": {"equation": "Fe -> Au"}}',
        ],
    )
    def test_bad_replies_mean_no_tool(self, reply: str) -> None:
        assert self.choose("What is 5 g of iron?", reply)[0] is None

    def test_long_questions_are_not_sent(self) -> None:
        _, llm = self.choose("1 " * 400)
        assert llm.json_prompts == []


class TestGrounding:
    @pytest.mark.parametrize(
        ("arguments", "question"),
        [
            ({"equation": "H2 + O2 -> H2O"}, "Balance hydrogen plus oxygen gives water"),
            ({"equation": "Fe^3+ + e^- -> Fe^2+"}, "Balance iron(III) to iron(II)"),
            ({"expression": "x^2 + 3x"}, "derivative of x squared plus three x"),
            ({"equation": "x^2 - 4 = 0"}, "where does x^2 - 4 cross the axis?"),
            ({"concentration": 1.8e-5}, "pH at 1.8 x 10^-5 M"),
            ({"temperature": 0, "pressure": 1}, "volume of a gas at STP"),
            ({"volume": 1500}, "in 1,500 mL"),
        ],
    )
    def test_accepts(self, arguments: dict[str, Any], question: str) -> None:
        assert ungrounded(arguments, question) == []

    @pytest.mark.parametrize(
        ("arguments", "question", "made_up"),
        [
            ({"volume": 0.25}, "in 250 mL", ["0.25"]),  # converting is the tool's job
            ({"expression": "x^3"}, "derivative of x squared", ["3"]),
            ({"equation": "2x = 10"}, "2x = 12", ["10"]),
            ({"amounts": [{"formula": "N2", "amount": 28}]}, "28.5 g of N2", ["28"]),
        ],
    )
    def test_rejects(self, arguments: dict[str, Any], question: str, made_up: list[str]) -> None:
        assert ungrounded(arguments, question) == made_up

    def test_defaults_are_allowed(self) -> None:
        llm = FakeProvider(json_replies=[call("differentiate", expression="x sin(x)", order=1)])
        assert ToolCaller(llm, REGISTRY).choose("slope of x sin(x)?", Subject.MATH) is not None


class TestPromptAndSchema:
    def test_prompt_lists_only_the_subjects_tools(self) -> None:
        tools = [t for t in REGISTRY if Subject.CHEM in t.subjects]
        prompt = build_tool_prompt("q", tools)
        assert "- molar_mass(formula: string)" in prompt
        assert "complexity(" not in prompt

    @pytest.mark.parametrize("subject", list(Subject))
    def test_prompt_fits_a_small_context(self, subject: Subject) -> None:
        tools = [t for t in REGISTRY if subject in t.subjects]
        history = [Message(Role.USER, "x" * 5000)] * 10
        prompt = build_tool_prompt("q" * 600, tools, history)
        assert len(prompt) < 5500  # about 1,600 tokens, inside the 2,048 default

    def test_schema_is_self_contained(self) -> None:
        text = json.dumps(choice_schema(REGISTRY))
        for unsupported in ("$ref", "$defs", "maxLength", "exclusiveMinimum"):
            assert unsupported not in text

    @pytest.mark.parametrize(
        ("question", "expected"),
        [
            ("How many grams are in two moles of NaCl?", True),
            ("what is CuSO4 used for", True),
            ("Explain recursion", False),
            ("Why is phenol acidic?", False),
            ("Fix this:\n```python\nx = 1\n```", False),
        ],
    )
    def test_gate(self, question: str, expected: bool) -> None:
        assert looks_computable(question) is expected
