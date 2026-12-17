from __future__ import annotations

import pytest

from stem_tutor.core.types import Subject
from stem_tutor.tools.base import ToolRegistry, ToolResult, default_registry
from stem_tutor.tools.chemistry import MolarityTool, MolarMassTool
from stem_tutor.tools.cs import ComplexityTool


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
        assert names == {"molar_mass", "molarity", "complexity"}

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
