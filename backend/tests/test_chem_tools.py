from __future__ import annotations

import pytest

from stem_tutor.core.types import Subject
from stem_tutor.tools.acidbase import PHArgs, PHTool
from stem_tutor.tools.base import ToolInputError, default_registry
from stem_tutor.tools.equations import BalanceError, BalanceTool, balance, parse_equation
from stem_tutor.tools.gas import IdealGasArgs, IdealGasTool
from stem_tutor.tools.numbers import to_float
from stem_tutor.tools.stoichiometry import LimitingReagentTool


class TestNumbers:
    @pytest.mark.parametrize(
        ("text", "value"),
        [
            ("2", 2.0),
            ("0.25", 0.25),
            (".5", 0.5),
            ("1,5", 1.5),
            ("−3", -3.0),
            ("1.8e-5", 1.8e-5),
            ("1.8 x 10^-5", 1.8e-5),
            ("1.8×10⁻⁵", 1.8e-5),
            ("6.02 * 10^23", 6.02e23),
        ],
    )
    def test_to_float(self, text: str, value: float) -> None:
        assert to_float(text) == pytest.approx(value)


class TestBalance:
    @pytest.mark.parametrize(
        ("equation", "expected"),
        [
            ("H2 + O2 -> H2O", "2 H2 + O2 → 2 H2O"),
            ("Fe + O2 → Fe2O3", "4 Fe + 3 O2 → 2 Fe2O3"),
            ("C3H8 + O2 = CO2 + H2O", "C3H8 + 5 O2 → 3 CO2 + 4 H2O"),
            ("C6H12O6 + O2 -> CO2 + H2O", "C6H12O6 + 6 O2 → 6 CO2 + 6 H2O"),
            ("Al + HCl -> AlCl3 + H2", "2 Al + 6 HCl → 2 AlCl3 + 3 H2"),
            (
                "KMnO4 + HCl -> KCl + MnCl2 + H2O + Cl2",
                "2 KMnO4 + 16 HCl → 2 KCl + 2 MnCl2 + 8 H2O + 5 Cl2",
            ),
            ("Ca(OH)2 + H3PO4 -> Ca3(PO4)2 + H2O", "3 Ca(OH)2 + 2 H3PO4 → Ca3(PO4)2 + 6 H2O"),
            ("CuSO4·5H2O -> CuSO4 + H2O", "CuSO4·5H2O → CuSO4 + 5 H2O"),
        ],
    )
    def test_balances(self, equation: str, expected: str) -> None:
        assert str(balance(equation)) == expected

    def test_ionic_equation_balances_charge(self) -> None:
        result = balance("MnO4^- + Fe^2+ + H^+ -> Mn^2+ + Fe^3+ + H2O")
        assert str(result) == "MnO4^- + 5 Fe^2+ + 8 H^+ → Mn^2+ + 5 Fe^3+ + 4 H2O"

    def test_half_equation_with_electrons(self) -> None:
        assert str(balance("Fe^3+ + e^- -> Fe^2+")) == "Fe^3+ + e^- → Fe^2+"
        assert str(balance("Cu^2+ + e -> Cu")) == "Cu^2+ + 2 e → Cu"

    def test_ignores_existing_coefficients_and_states(self) -> None:
        assert str(balance("2H2(g) + O2(g) -> 2H2O(l)")) == "2 H2 + O2 → 2 H2O"

    def test_two_reactions_in_one(self) -> None:
        with pytest.raises(BalanceError, match="more than one way"):
            balance("H2 + O2 -> H2O + H2O2")

    def test_element_on_one_side_only(self) -> None:
        with pytest.raises(BalanceError, match="Cl appears only on the left"):
            balance("NaCl -> Na")

    def test_no_positive_solution(self) -> None:
        with pytest.raises(BalanceError, match="positive coefficients"):
            balance("NaCl -> Na + Cl2 + O2")

    @pytest.mark.parametrize("bad", ["H2 + O2", "-> H2O", "H2 -> H2O -> O2", "H2 + -> H2"])
    def test_malformed(self, bad: str) -> None:
        with pytest.raises(BalanceError):
            balance(bad)

    def test_unknown_element(self) -> None:
        with pytest.raises(BalanceError, match="Xy"):
            parse_equation("Xy + O2 -> XyO2")

    def test_tool_strips_surrounding_words(self) -> None:
        tool = BalanceTool()
        q = "Can you balance the equation: Fe + O2 -> Fe2O3 please?"
        assert tool.matches(q)
        answer = tool.run(q).answer
        assert answer.startswith("**4 Fe + 3 O2 → 2 Fe2O3**")
        assert "| O | 6 | 6 |" in answer

    def test_tool_needs_an_arrow(self) -> None:
        assert not BalanceTool().matches("how do I balance equations?")

    def test_tool_reports_charge_row(self) -> None:
        answer = BalanceTool().run("balance Fe^3+ + e^- -> Fe^2+").answer
        assert "| charge | +2 | +2 |" in answer

    def test_data(self) -> None:
        data = (
            default_registry(load_plugins=False)
            .call("balance_equation", {"equation": "H2 + O2 -> H2O"})
            .data
        )
        assert data["reactants"] == [
            {"species": "H2", "coefficient": 2},
            {"species": "O2", "coefficient": 1},
        ]


class TestIdealGas:
    tool = IdealGasTool()

    @pytest.mark.parametrize(
        ("question", "expected"),
        [
            ("Volume of 2 mol of an ideal gas at 1 atm and 300 K?", "V = **49.23 L**"),
            ("What volume does 16 g of O2 gas occupy at STP?", "V = **11.21 L**"),
            ("ideal gas: 0.5 mol in 10 L at 25 °C, pressure?", "P = **1.223 atm** (123.9 kPa)"),
            ("Ideal gas with 1 mol in 22.4 L at 760 mmHg: temperature?", "T = **273 K**"),
            ("How many moles of gas are in 500 mL at 2 atm and 300 K?", "n = **0.04062 mol**"),
        ],
    )
    def test_solves(self, question: str, expected: str) -> None:
        assert self.tool.matches(question)
        assert self.tool.run(question).answer.startswith(expected)

    def test_shows_conversions(self) -> None:
        answer = self.tool.run("ideal gas: 0.5 mol at 25 °C and 101.325 kPa, volume?").answer
        assert "T = 25 °C + 273.15 = 298.15 K" in answer
        assert "P = 101.3 kPa = 1 atm" in answer

    def test_stp_note(self) -> None:
        assert "273.15 K and P = 1 atm" in self.tool.run("1 mol of gas at STP, volume?").answer

    def test_needs_three_quantities(self) -> None:
        assert "exactly three" in self.tool.run("ideal gas at 300 K, volume?").answer

    def test_does_not_grab_unrelated_questions(self) -> None:
        assert not self.tool.matches("why do gases expand when heated?")
        assert not self.tool.matches("molarity of 0.5 mol in 250 mL")

    def test_structured(self) -> None:
        args = IdealGasArgs(volume=22.4, moles=1, temperature=0, temperature_unit="C")
        assert self.tool.invoke(args).data["pressure"] == pytest.approx(1.0, rel=1e-3)

    def test_rejects_below_absolute_zero(self) -> None:
        reg = default_registry(load_plugins=False)
        with pytest.raises(ToolInputError, match="absolute zero"):
            reg.call(
                "ideal_gas",
                {"volume": 1, "moles": 1, "temperature": -300, "temperature_unit": "C"},
            )


class TestPH:
    tool = PHTool()

    @pytest.mark.parametrize(
        ("question", "ph"),
        [
            ("What is the pH of 0.01 M HCl?", "2.00"),
            ("pH of 0.05 M Ba(OH)2", "13.00"),
            ("pH of 0.1 M acetic acid", "2.88"),
            ("pH of 0.2 M NH3", "11.28"),
            ("pH of 0.1 M phenol", "5.50"),
            ("pH of 5 mM nitric acid", "2.30"),
            ("pH of 0.1 M HA with Ka = 1.8e-5", "2.88"),
            ("pH of 0.1 M of a weak base, Kb = 1.8 x 10^-5", "11.12"),
            ("pH of 0.001 M strong base", "11.00"),
            ("what is the pH if [H+] = 3.2 x 10^-4", "3.49"),
            ("pH when [OH-] = 1e-3 M", "11.00"),
            ("If pOH = 4.5, what is the pH?", "9.50"),
        ],
    )
    def test_ph(self, question: str, ph: str) -> None:
        assert self.tool.matches(question)
        assert self.tool.run(question).answer.startswith(f"pH = **{ph}**")

    def test_very_dilute_acid_includes_water(self) -> None:
        answer = self.tool.run("pH of 1e-8 M HCl").answer
        assert answer.startswith("pH = **6.98**")
        assert "water's own ions" in answer

    def test_weak_acid_shows_shortcut_check(self) -> None:
        answer = self.tool.run("pH of 0.1 M acetic acid").answer
        assert "1.3% ionised" in answer
        assert "fine here" in answer
        assert "would be off" in self.tool.run("pH of 0.001 M HF").answer

    def test_sulfuric_acid_note(self) -> None:
        assert "second" in self.tool.run("pH of 0.01 M H2SO4").answer

    def test_unknown_species_asks_for_ka(self) -> None:
        assert "Ka" in self.tool.run("pH of 0.1 M HZ").answer

    def test_weak_without_k(self) -> None:
        assert "Ka or Kb" in self.tool.run("pH of 0.1 M weak acid").answer

    def test_needs_something(self) -> None:
        assert "concentration" in self.tool.run("what does pH measure?").answer

    def test_matches(self) -> None:
        assert self.tool.matches("find the pOH")
        assert not self.tool.matches("phenol reacts with NaOH")

    def test_structured(self) -> None:
        result = self.tool.invoke(PHArgs(concentration=0.1, species="ammonia"))
        assert result.data["ph"] == pytest.approx(11.13, abs=0.01)
        assert result.data["hydronium"] * result.data["hydroxide"] == pytest.approx(1e-14)

    def test_only_one_direct_value(self) -> None:
        with pytest.raises(ValueError, match="only one"):
            PHArgs(ph=3, poh=11)


def test_tools_route_by_question() -> None:
    reg = default_registry(load_plugins=False)
    cases = {
        "balance H2 + O2 -> H2O": "balance_equation",
        "pH of 0.1 M HCl": "ph",
        "volume of 1 mol of ideal gas at 1 atm and 273 K": "ideal_gas",
        "molar mass of NaCl": "molar_mass",
        "molarity of 0.5 mol in 1 L": "molarity",
    }
    for question, name in cases.items():
        tool = reg.find(question, Subject.CHEM)
        assert tool is not None, question
        assert tool.name == name


class TestLimitingReagent:
    tool = LimitingReagentTool()

    @pytest.mark.parametrize(
        "question",
        [
            "What is the limiting reagent for N2 + H2 -> NH3 with 28 g N2 and 5 g H2?",
            "If 28 g of N2 reacts with 5 g of H2, which is limiting? N2 + H2 -> NH3",
            "Limiting reagent: 28 g of N2 + 5 g of H2 -> NH3",
        ],
    )
    def test_reads_question(self, question: str) -> None:
        assert self.tool.matches(question)
        data = self.tool.run(question).data
        assert data["limiting_reagent"] == "H2"
        assert data["yields"][0]["grams"] == pytest.approx(28.16, abs=0.01)
        left = {e["formula"]: e["moles"] for e in data["excess"]}
        assert left["N2"] == pytest.approx(0.1728, abs=1e-4)
        assert left["H2"] == 0

    def test_exact_ratio(self) -> None:
        result = self.tool.run("limiting reagent: 2 mol H2 and 1 mol O2, H2 + O2 -> H2O")
        assert result.data["limiting_reagent"] is None
        assert "right ratio" in result.answer

    @pytest.mark.parametrize(
        ("question", "message"),
        [
            ("limiting reagent in N2 + H2 -> NH3 with 28 g N2", "also need the amount of H2"),
            ("limiting reagent in N2 + H2 -> NH3 with 2 g He and 3 g H2", "isn't a reactant"),
            ("limiting reagent in N2 + H2 -> NH3", "give me the equation and the amount"),
        ],
    )
    def test_says_what_is_missing(self, question: str, message: str) -> None:
        result = self.tool.run(question)
        assert message in result.answer
        assert not result.data

    def test_balance_questions_still_go_to_the_balancer(self) -> None:
        assert not self.tool.matches("Balance N2 + H2 -> NH3")
