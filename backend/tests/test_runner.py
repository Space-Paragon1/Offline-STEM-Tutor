from __future__ import annotations

import os
import sys
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from stem_tutor.runner import RunLimits, explain, parse_error, run_python

FAST = RunLimits(timeout_s=2)
posix_only = pytest.mark.skipif(os.name != "posix", reason="resource limits are POSIX-only")


def run(code: str, stdin: str = "") -> tuple[str, str | None]:
    result = run_python(code, stdin, FAST)
    return result.status, explain(result, code, FAST)


class TestRunning:
    def test_output_and_input(self) -> None:
        result = run_python("name = input()\nprint(f'Hi {name}!')\nprint(2 ** 10)", "Ada\n", FAST)
        assert result.status == "ok"
        assert result.stdout == "Hi Ada!\n1024\n"
        assert result.exit_code == 0
        assert result.error is None

    def test_standard_library_imports(self) -> None:
        code = "import json, math, random, collections, itertools, datetime, statistics, heapq\n"
        code += "print(json.dumps(sorted(collections.Counter('abca').items())))"
        result = run_python(code, limits=FAST)
        assert result.stdout.strip() == '[["a", 2], ["b", 1], ["c", 1]]'

    def test_files_in_own_folder(self) -> None:
        code = "open('notes.txt', 'w').write('kept')\nprint(open('notes.txt').read())"
        assert run_python(code, limits=FAST).stdout == "kept\n"

    def test_each_run_starts_clean(self) -> None:
        run_python("open('left.txt', 'w').write('x')", limits=FAST)
        assert (
            run_python("import os; print(os.listdir('.'))", limits=FAST).stdout == "['main.py']\n"
        )

    def test_sys_exit_code(self) -> None:
        result = run_python("import sys\nprint('bye')\nsys.exit(3)", limits=FAST)
        assert (result.status, result.exit_code, result.stdout) == ("error", 3, "bye\n")

    def test_traceback_shows_only_student_frames(self) -> None:
        result = run_python("def f(xs):\n    return xs[5]\n\nf([1, 2])", limits=FAST)
        assert result.error is not None
        assert (result.error.type, result.error.line) == ("IndexError", 2)
        assert "_guard.py" not in result.stderr
        assert 'File "main.py", line 4' in result.stderr


class TestLimits:
    def test_infinite_loop_times_out(self) -> None:
        status, why = run("while True:\n    pass")
        assert status == "timeout"
        assert why is not None
        assert "loop" in why

    def test_endless_output_is_stopped(self) -> None:
        result = run_python("while True:\n    print('x' * 1000)", limits=FAST)
        assert result.status == "output_limit"
        assert result.truncated
        assert len(result.stdout) <= FAST.output_kb * 1024

    @pytest.mark.parametrize(
        ("code", "what"),
        [
            ("import socket\nsocket.create_connection(('example.com', 80))", "network"),
            ("import subprocess\nsubprocess.run(['ls'])", "start other programs"),
            ("import os\nos.system('echo hi')", "start or stop other programs"),
            ("import ctypes\nctypes.CDLL(None)", "native libraries"),
        ],
    )
    def test_blocked_actions(self, code: str, what: str) -> None:
        result = run_python(code, limits=FAST)
        assert result.error is not None
        assert result.error.type == "PermissionError"
        assert what in result.error.message

    @posix_only
    def test_fork_is_blocked(self) -> None:
        result = run_python("import os\nos.fork()", limits=FAST)
        assert result.error is not None
        assert result.error.type == "PermissionError"

    def test_cannot_write_outside(self, tmp_path: Path) -> None:
        target = tmp_path / "escape.txt"
        result = run_python(f"open({str(target)!r}, 'w').write('x')", limits=FAST)
        assert result.status == "error"
        assert not target.exists()

    def test_cannot_delete_outside(self, tmp_path: Path) -> None:
        target = tmp_path / "keep.txt"
        target.write_text("precious")
        run_python(f"import os\nos.remove({str(target)!r})", limits=FAST)
        assert target.read_text() == "precious"

    def test_cannot_read_outside(self, tmp_path: Path) -> None:
        secret = tmp_path / "secret.txt"
        secret.write_text("s3cret")
        result = run_python(f"print(open({str(secret)!r}).read())", limits=FAST)
        assert "s3cret" not in result.stdout
        assert result.error is not None
        assert result.error.type == "PermissionError"

    def test_environment_is_empty(self) -> None:
        result = run_python("import os\nprint(sorted(os.environ))", limits=FAST)
        assert "HOME" not in result.stdout

    @pytest.mark.skipif(not sys.platform.startswith("linux"), reason="RLIMIT_AS is Linux-only")
    def test_memory_limit(self) -> None:
        result = run_python("x = bytearray(2 * 1024 ** 3)", limits=RunLimits(timeout_s=5))
        assert result.error is not None
        assert result.error.type == "MemoryError"


class TestExplain:
    @pytest.mark.parametrize(
        ("code", "stdin", "needle"),
        [
            ("total = 0\nfor i in range(3):\n    totl += i", "", "Did you mean `total`?"),
            ("n = 5\nprint('n is ' + n)", "", "combining text and a number on line 2"),
            ("x = input()\nprint(x + 1)", "4\n", "`int(...)`"),
            ("xs = [1, 2, 3]\nprint(xs[3])", "", "indexes 0 to n − 1"),
            ("d = {}\nd['a']", "", "no key 'a'"),
            ("print(1 / 0)", "", "divided by zero on line 1"),
            ("if True\n    print(1)", "", "expected a colon"),
            ("print('hi'", "", "isn't closed"),
            ("def f(n):\n    return f(n + 1)\nf(1)", "", "base case"),
            ("if True:\nprint(1)", "", "indentation"),
            ("int('abc')", "", "whole number"),
            ("x = [3, 1].sort()\nx[0]", "", "`None`"),
            ("import numpyy", "", "offline"),
            ("input()", "", "input box"),
            ("count = 0\ndef inc():\n    count += 1\ninc()", "", "local"),
        ],
    )
    def test_hints(self, code: str, stdin: str, needle: str) -> None:
        status, why = run(code, stdin)
        assert status == "error"
        assert why is not None
        assert needle in why

    def test_no_explanation_when_it_worked(self) -> None:
        assert run("print(1)") == ("ok", None)

    def test_parse_error(self) -> None:
        tb = (
            "Traceback (most recent call last):\n"
            '  File "main.py", line 7, in <module>\n'
            "KeyError: 3\n"
        )
        err = parse_error(tb)
        assert err is not None
        assert (err.type, err.message, err.line) == ("KeyError", "3", 7)
        assert parse_error("") is None
        assert parse_error("just some text") is None


class TestRunAPI:
    def test_run(self, client: TestClient) -> None:
        r = client.post("/v1/run", json={"code": "print(sum(range(5)))"})
        assert r.status_code == 200
        assert r.json()["stdout"] == "10\n"
        assert r.json()["explanation"] is None

    def test_error_is_explained(self, client: TestClient) -> None:
        body = client.post("/v1/run", json={"code": "print(1/0)"}).json()
        assert body["status"] == "error"
        assert body["error"] == {
            "type": "ZeroDivisionError",
            "message": "division by zero",
            "line": 1,
        }
        assert "divided by zero" in body["explanation"]

    def test_health_reports_runner(self, client: TestClient) -> None:
        assert client.get("/v1/health").json()["code_runner"] is True

    def test_can_be_disabled(self, client: TestClient) -> None:
        settings = client.app.state.services.tutor.settings  # type: ignore[attr-defined]
        settings.enable_code_runner = False
        assert client.post("/v1/run", json={"code": "print(1)"}).status_code == 403

    def test_rejects_empty_code(self, client: TestClient) -> None:
        assert client.post("/v1/run", json={"code": ""}).status_code == 422
