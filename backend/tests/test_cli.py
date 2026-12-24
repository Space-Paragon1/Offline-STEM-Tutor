from __future__ import annotations

from pathlib import Path

import pytest

import stem_tutor
from stem_tutor.cli import main
from stem_tutor.config import get_settings


@pytest.fixture(autouse=True)
def _isolated_settings(monkeypatch: pytest.MonkeyPatch, data_dir: Path) -> None:
    monkeypatch.setenv("STEM_TUTOR_LLM_PROVIDER", "fake")
    monkeypatch.setenv("STEM_TUTOR_DATA_DIR", str(data_dir))
    monkeypatch.setenv("STEM_TUTOR_ENABLE_VECTOR_SEARCH", "false")
    get_settings.cache_clear()
    yield
    get_settings.cache_clear()


def test_tools(capsys: pytest.CaptureFixture[str]) -> None:
    assert main(["tools"]) == 0
    out = capsys.readouterr().out
    assert "molar_mass" in out
    assert "complexity" in out


def test_tools_check(capsys: pytest.CaptureFixture[str]) -> None:
    assert main(["tools", "--check"]) == 0
    assert "pass the plugin checks" in capsys.readouterr().out


def test_tools_call(capsys: pytest.CaptureFixture[str]) -> None:
    args = '{"equation": "H2 + O2 -> H2O"}'
    assert main(["tools", "--call", "balance_equation", "--args", args]) == 0
    out = capsys.readouterr().out
    assert "2 H2 + O2 → 2 H2O" in out
    assert '"balanced"' in out


@pytest.mark.parametrize(
    ("argv", "code", "message"),
    [
        (["--call", "nope"], 2, "No tool named"),
        (["--call", "ph", "--args", "{bad"], 2, "isn't valid JSON"),
        (["--call", "ideal_gas", "--args", '{"volume": 1}'], 1, "exactly three"),
    ],
)
def test_tools_call_errors(
    capsys: pytest.CaptureFixture[str], argv: list[str], code: int, message: str
) -> None:
    assert main(["tools", *argv]) == code
    assert message in capsys.readouterr().err


def test_ingest_then_ask(capsys: pytest.CaptureFixture[str]) -> None:
    assert main(["ingest"]) == 0
    assert "Indexed 15 chunks" in capsys.readouterr().out

    assert main(["ask", "-s", "chem", "why", "is", "phenol", "acidic"]) == 0
    captured = capsys.readouterr()
    assert "You asked: why is phenol acidic" in captured.out
    assert "phenol.txt" in captured.out
    assert "[llm" in captured.err


def test_ask_uses_tools(capsys: pytest.CaptureFixture[str]) -> None:
    assert main(["ask", "-s", "chem", "molar mass of NaCl"]) == 0
    assert "58.440 g/mol" in capsys.readouterr().out


@pytest.mark.parametrize(
    ("question", "subject", "answer"),
    [
        ("Balance H2 + O2 -> H2O", "chem", "2 H2 + O2 → 2 H2O"),
        ("What is the time complexity of merge sort?", "cs", "O(n log n)"),
        ("differentiate x^2", "math", "2"),
        ("why is phenol acidic", "cs", "You asked: why is phenol acidic"),  # no tool fits
    ],
)
def test_ask_picks_the_subject(
    capsys: pytest.CaptureFixture[str], question: str, subject: str, answer: str
) -> None:
    assert main(["ask", question]) == 0
    captured = capsys.readouterr()
    assert f"Subject: {subject} " in captured.err
    assert answer in captured.out


def test_ask_keeps_the_chosen_subject(capsys: pytest.CaptureFixture[str]) -> None:
    assert main(["ask", "-s", "cs", "Balance H2 + O2 -> H2O"]) == 0
    captured = capsys.readouterr()
    assert "Subject:" not in captured.err
    assert "2 H2 + O2" not in captured.out


def test_install_hints_work_outside_a_source_checkout() -> None:
    package = Path(stem_tutor.__file__).parent
    for file in package.rglob("*.py"):
        assert "'.[" not in file.read_text(encoding="utf-8"), file


def test_version(capsys: pytest.CaptureFixture[str]) -> None:
    with pytest.raises(SystemExit) as exc:
        main(["--version"])
    assert exc.value.code == 0
    assert "stem-tutor" in capsys.readouterr().out


def test_practice_and_progress(
    capsys: pytest.CaptureFixture[str], monkeypatch: pytest.MonkeyPatch
) -> None:
    answers = iter(["a", "b"])
    monkeypatch.setattr("builtins.input", lambda _prompt="": next(answers))
    assert main(["practice", "--skill", "data-structures", "-n", "2"]) == 0
    out = capsys.readouterr().out
    assert "Question 1/2 · Data structures" in out
    assert "Mastery: 20% →" in out
    assert "Score:" in out

    assert main(["progress", "-s", "cs"]) == 0
    out = capsys.readouterr().out
    assert "Data structures" in out
    assert "Attempts: 2" in out


def test_practice_stops_at_end_of_input(
    capsys: pytest.CaptureFixture[str], monkeypatch: pytest.MonkeyPatch
) -> None:
    def no_input(_prompt: str = "") -> str:
        raise EOFError

    monkeypatch.setattr("builtins.input", no_input)
    assert main(["practice", "-s", "chem", "-n", "3"]) == 0
    assert "Score: 0/3" in capsys.readouterr().out


def test_practice_unknown_skill(capsys: pytest.CaptureFixture[str]) -> None:
    assert main(["practice", "--skill", "alchemy"]) == 2
    assert "Unknown skill" in capsys.readouterr().err


def test_packs(capsys: pytest.CaptureFixture[str], tmp_path: Path) -> None:
    assert main(["packs"]) == 0
    assert "intro-chemistry" in capsys.readouterr().out

    from stem_tutor.learning import BUILTIN_PACKS_DIR

    bad = tmp_path / "bad.json"
    bad.write_text('{"id": "x"}')
    assert main(["packs", "--validate", str(BUILTIN_PACKS_DIR / "intro-cs.json"), str(bad)]) == 1
    captured = capsys.readouterr()
    assert "✓ intro-cs 1.1.0" in captured.out
    assert "✗ bad.json" in captured.err


def test_teacher_code(capsys: pytest.CaptureFixture[str]) -> None:
    def code(*args: str) -> str:
        assert main(["teacher-code", *args]) == 0
        return capsys.readouterr().out.strip()

    first = code()
    assert len(first) == 14
    assert code() == first
    assert code("--new") != first
