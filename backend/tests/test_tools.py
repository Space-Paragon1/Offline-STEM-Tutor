from __future__ import annotations

import pytest

from stem_tutor.core.types import Subject
from stem_tutor.tools.base import (
    TOOL_NAME_RE,
    StructuredTool,
    ToolError,
    ToolInputError,
    ToolRegistry,
    ToolResult,
    UnknownToolError,
    default_registry,
    input_schema,
)
from stem_tutor.tools.chemistry import MolarityTool, MolarMassTool
from stem_tutor.tools.cs import ComplexityTool
from stem_tutor.tools.testing import assert_valid_tool, check_tool


class TestMolarMassTool:
    tool = MolarMassTool()

    def test_answers_with_breakdown(self) -> None:
        answer = self.tool.run("What is the molar mass of Ca(OH)2?").answer
        assert "74.092 g/mol" in answer
        assert "| Ca | 1 |" in answer

    def test_asks_for_formula_when_missing(self) -> None:
        assert "formula" in self.tool.run("what is the molar mass?").answer.lower()

    @pytest.mark.parametrize(
        "q", ["molar mass of NaCl", "Molecular weight of H2O", "formula mass of CO2"]
    )
    def test_matches(self, q: str) -> None:
        assert self.tool.matches(q)

    def test_does_not_match_unrelated(self) -> None:
        assert not self.tool.matches("explain covalent bonds")


class TestMolarityTool:
    tool = MolarityTool()

    @pytest.mark.parametrize(
        ("question", "expected"),
        [
            ("What is the molarity of 0.5 mol in 250 mL?", "2 mol/L"),
            ("molarity of 0.5 mol in 1 L", "0.5 mol/L"),
            ("molarity of 250 mmol in 500 mL", "0.5 mol/L"),
            ("What is the molarity of 10 g NaCl in 500 mL?", "0.3422 mol/L"),
            ("molarity of 5.844 g NaCl in 0.1 L", "1 mol/L"),
            ("molarity of 1 kg NaOH in 10 L", "2.5 mol/L"),
        ],
    )
    def test_computes(self, question: str, expected: str) -> None:
        assert expected in self.tool.run(question).answer

    def test_shows_working(self) -> None:
        answer = self.tool.run("molarity of 10 g NaCl in 500 mL").answer
        assert "n = m / M" in answer
        assert "500 mL = 0.5 L" in answer

    def test_explains_missing_inputs(self) -> None:
        assert "moles and volume" in self.tool.run("what is molarity?").answer

    def test_mass_without_formula(self) -> None:
        assert "no formula" in self.tool.run("molarity of 10 g in 500 mL").answer

    def test_zero_volume(self) -> None:
        assert "greater than zero" in self.tool.run("molarity of 1 mol in 0 L").answer


class TestComplexityTool:
    tool = ComplexityTool()

    @pytest.mark.parametrize(
        ("question", "expected"),
        [
            ("What is the time complexity of binary search?", "O(log n)"),
            ("big O of merge sort", "O(n log n)"),
            ("worst case runtime of quicksort", "O(n²)"),
            ("complexity of BFS", "O(V + E)"),
            ("time complexity of a binary search tree lookup", "Binary search tree"),
        ],
    )
    def test_known_algorithms(self, question: str, expected: str) -> None:
        assert self.tool.matches(question)
        assert expected in self.tool.run(question).answer

    def test_unknown_algorithm_falls_through_to_llm(self) -> None:
        assert not self.tool.matches("what is the complexity of my weird algorithm")

    def test_needs_complexity_keyword(self) -> None:
        assert not self.tool.matches("explain merge sort")


class EchoTool:
    name = "echo"
    description = "Echoes the question."
    subjects = frozenset({Subject.CS})

    def matches(self, question: str) -> bool:
        return question.startswith("echo")

    def run(self, question: str) -> ToolResult:
        return ToolResult(question)


class TestRegistry:
    def test_default_registry_has_builtins(self) -> None:
        names = {t.name for t in default_registry(load_plugins=False)}
        assert names - {"structure"} == {  # needs RDKit, which is optional
            "balance_equation",
            "combine_resistors",
            "convert_units",
            "physics",
            "molarity",
            "ph",
            "ideal_gas",
            "molar_mass",
            "limiting_reagent",
            "complexity",
            "solve_equation",
            "differentiate",
            "integrate",
            "limit",
            "simplify",
        }

    def test_find_respects_subject(self) -> None:
        reg = default_registry(load_plugins=False)
        assert reg.find("molar mass of NaCl", Subject.CHEM) is not None
        assert reg.find("molar mass of NaCl", Subject.CS) is None

    def test_molarity_wins_over_molar_mass(self) -> None:
        reg = default_registry(load_plugins=False)
        tool = reg.find("molarity of 10 g NaCl (molar mass 58.44) in 1 L", Subject.CHEM)
        assert tool is not None
        assert tool.name == "molarity"

    def test_register_custom_tool(self) -> None:
        reg = ToolRegistry([EchoTool()])
        tool = reg.find("echo hi", Subject.CS)
        assert tool is not None
        assert tool.run("echo hi").answer == "echo hi"

    def test_duplicate_names_rejected(self) -> None:
        with pytest.raises(ValueError, match="already registered"):
            ToolRegistry([EchoTool(), EchoTool()])

    def test_non_tools_rejected(self) -> None:
        with pytest.raises(TypeError):
            ToolRegistry().register(object())  # type: ignore[arg-type]

    def test_entry_points_load_without_duplicates(self) -> None:
        reg = default_registry(load_plugins=True)
        assert len({t.name for t in reg}) == len(reg)


class TestStructuredCalls:
    reg = default_registry(load_plugins=False)

    def test_every_builtin_is_structured_with_a_valid_name(self) -> None:
        for tool in self.reg:
            assert isinstance(tool, StructuredTool), tool.name
            assert TOOL_NAME_RE.match(tool.name)

    def test_call_returns_answer_and_data(self) -> None:
        result = self.reg.call("molar_mass", {"formula": "H2SO4"})
        assert "98.072 g/mol" in result.answer
        assert result.data == {"formula": "H2SO4", "molar_mass": 98.072, "unit": "g/mol"}

    def test_molarity_from_mass(self) -> None:
        result = self.reg.call(
            "molarity", {"mass_g": 10, "formula": "NaCl", "volume": 500, "volume_unit": "mL"}
        )
        assert result.data["molarity"] == pytest.approx(0.3422, rel=1e-3)

    def test_complexity_by_name(self) -> None:
        assert self.reg.call("complexity", {"algorithm": "heapsort"}).data["worst"] == "O(n log n)"

    def test_bad_arguments_name_the_field(self) -> None:
        with pytest.raises(ToolInputError, match="formula") as info:
            self.reg.call("molar_mass", {})
        assert info.value.errors[0]["loc"] == ("formula",)

    def test_cross_field_rule_reads_cleanly(self) -> None:
        with pytest.raises(ToolInputError, match=r"^give either moles, or mass_g and formula$"):
            self.reg.call("molarity", {"volume": 1})

    def test_tool_failure_is_a_tool_error(self) -> None:
        with pytest.raises(ToolError, match="couldn't read"):
            self.reg.call("molar_mass", {"formula": "Xx2"})

    def test_unknown_tool(self) -> None:
        with pytest.raises(UnknownToolError):
            self.reg.call("nope", {})

    def test_free_text_tool_gets_a_question_schema(self) -> None:
        class Echo:
            name = "echo"
            description = "Echoes."
            subjects = frozenset({Subject.CS})

            def matches(self, question: str) -> bool:
                return True

            def run(self, question: str) -> ToolResult:
                return ToolResult(question.upper())

        reg = ToolRegistry([Echo()])
        assert input_schema(Echo())["required"] == ["question"]
        assert reg.call("echo", {"question": "hi"}).answer == "HI"

    def test_schemas_are_json_schema_objects(self) -> None:
        for tool in self.reg:
            schema = input_schema(tool)
            assert schema["type"] == "object"
            assert "title" not in schema


class TestContractChecks:
    def test_builtins_pass(self) -> None:
        for tool in default_registry(load_plugins=False):
            assert_valid_tool(tool)

    def test_reports_each_problem(self) -> None:
        class Bad:
            name = "Bad Name"
            description = ""
            subjects = frozenset({"chem"})

            def matches(self, question: str) -> str:
                return "yes"

            def run(self, question: str) -> ToolResult:
                return ToolResult("")

        problems = check_tool(Bad())
        assert len(problems) == 4
        assert any("name 'Bad Name'" in p for p in problems)
        assert any("description" in p for p in problems)
        assert any("Subject values" in p for p in problems)
        assert any("must return a bool" in p for p in problems)
        with pytest.raises(AssertionError, match="Invalid tool"):
            assert_valid_tool(Bad())

    def test_not_a_tool(self) -> None:
        assert "isn't a tool" in check_tool(object())[0]

    def test_matches_that_raises(self) -> None:
        class Crashy:
            name = "crashy"
            description = "Crashes."
            subjects = frozenset({Subject.CS})

            def matches(self, question: str) -> bool:
                raise RuntimeError("boom")

            def run(self, question: str) -> ToolResult:
                return ToolResult("")

        assert check_tool(Crashy()) == ["matches('') raised RuntimeError: boom"]
