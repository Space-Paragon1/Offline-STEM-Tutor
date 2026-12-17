from __future__ import annotations

from pathlib import Path

import pytest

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


def test_ingest_then_ask(capsys: pytest.CaptureFixture[str]) -> None:
    assert main(["ingest"]) == 0
    assert "Indexed 3 chunks" in capsys.readouterr().out

    assert main(["ask", "-s", "chem", "why", "is", "phenol", "acidic"]) == 0
    captured = capsys.readouterr()
    assert "You asked: why is phenol acidic" in captured.out
    assert "phenol.txt" in captured.out
    assert "[llm" in captured.err


def test_ask_uses_tools(capsys: pytest.CaptureFixture[str]) -> None:
    assert main(["ask", "-s", "chem", "molar mass of NaCl"]) == 0
    assert "58.440 g/mol" in capsys.readouterr().out


def test_version(capsys: pytest.CaptureFixture[str]) -> None:
    with pytest.raises(SystemExit) as exc:
        main(["--version"])
    assert exc.value.code == 0
    assert "stem-tutor" in capsys.readouterr().out
