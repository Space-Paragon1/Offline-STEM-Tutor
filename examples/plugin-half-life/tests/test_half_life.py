import pytest
from stem_tutor.tools.base import default_registry
from stem_tutor.tools.testing import assert_valid_tool

from stem_tutor_half_life import HalfLifeArgs, HalfLifeTool


def test_meets_the_plugin_contract() -> None:
    assert_valid_tool(HalfLifeTool())


def test_is_discovered_through_its_entry_point() -> None:
    assert default_registry().get("half_life") is not None


@pytest.mark.parametrize(
    ("args", "key", "expected"),
    [
        ({"initial": 100, "half_life": 5730, "time": 11460}, "remaining", 25.0),
        ({"remaining": 25, "half_life": 5730, "time": 11460}, "initial", 100.0),
        ({"initial": 100, "remaining": 25, "half_life": 5730}, "time", 11460.0),
        ({"initial": 80, "remaining": 10, "time": 24}, "half_life", 8.0),
    ],
)
def test_solves_for_the_missing_value(args: dict[str, float], key: str, expected: float) -> None:
    result = HalfLifeTool().invoke(HalfLifeArgs(**args))
    assert result.data[key] == pytest.approx(expected)


def test_free_text() -> None:
    tool = HalfLifeTool()
    question = "C-14's half-life is 5730 years. How much of 100 g is left after 17190 years?"
    assert tool.matches(question)
    assert tool.run(question).answer.startswith("Amount left: **12.5**")


def test_through_the_registry() -> None:
    result = default_registry().call("half_life", {"initial": 1, "remaining": 0.5, "time": 3})
    assert result.data["half_life"] == pytest.approx(3.0)


def test_rejects_growth() -> None:
    with pytest.raises(ValueError, match="remaining can't be more"):
        HalfLifeArgs(initial=1, remaining=2, time=1)
