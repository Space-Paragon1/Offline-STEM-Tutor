"""Run a short Python program in a separate, restricted interpreter."""

from __future__ import annotations

import math
import os
import re
import signal
import subprocess
import sys
import tempfile
import threading
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Literal

GUARD = Path(__file__).with_name("_guard.py")

RunStatus = Literal["ok", "error", "timeout", "output_limit"]

_LAST_LINE_RE = re.compile(r"^([A-Za-z_][\w.]*)(?::\s?(.*))?$")
_LINE_RE = re.compile(r'File "main\.py", line (\d+)')

# At most this many programs run at once; more wait their turn.
_SLOTS = threading.BoundedSemaphore(2)


@dataclass(frozen=True)
class RunLimits:
    timeout_s: float = 5.0
    memory_mb: int = 512  # enforced on Linux only
    output_kb: int = 64  # output returned to the caller
    file_kb: int = 1024  # largest file the program may write, its output included


@dataclass(frozen=True)
class PythonError:
    type: str
    message: str
    line: int | None


@dataclass(frozen=True)
class RunResult:
    status: RunStatus
    stdout: str
    stderr: str
    exit_code: int | None
    duration_ms: float
    truncated: bool
    error: PythonError | None


def _read(path: Path, limit: int) -> tuple[str, bool]:
    with path.open("rb") as f:
        data = f.read(limit + 1)
    truncated = len(data) > limit
    return data[:limit].decode("utf-8", errors="replace"), truncated


def parse_error(stderr: str) -> PythonError | None:
    """The exception at the end of a traceback, and the student's line it came from."""
    lines = [ln for ln in stderr.strip().splitlines() if ln.strip()]
    if not lines:
        return None
    m = _LAST_LINE_RE.match(lines[-1].strip())
    if not m or not (m.group(1).endswith(("Error", "Exception", "Interrupt", "Exit"))):
        return None
    numbers = _LINE_RE.findall(stderr)
    return PythonError(
        type=m.group(1).rsplit(".", 1)[-1],
        message=(m.group(2) or "").strip(),
        line=int(numbers[-1]) if numbers else None,
    )


def _kill(proc: subprocess.Popen[bytes]) -> None:
    try:
        if os.name == "posix":
            os.killpg(proc.pid, signal.SIGKILL)
        else:  # pragma: no cover - Windows
            proc.kill()
    except (ProcessLookupError, PermissionError):
        pass


def run_python(code: str, stdin: str = "", limits: RunLimits | None = None) -> RunResult:
    """Run ``code`` as ``main.py`` in a fresh temporary folder and collect its output."""
    limits = limits or RunLimits()
    with _SLOTS, tempfile.TemporaryDirectory(prefix="stem-tutor-run-") as tmp:
        root = Path(tmp)
        work = root / "work"  # the program's folder; its output files live outside it
        work.mkdir()
        (work / "main.py").write_text(code, encoding="utf-8")
        out_path, err_path = root / "stdout", root / "stderr"
        cmd = [
            sys.executable, "-I", "-B", "-X", "utf8", str(GUARD), str(work),
            str(math.ceil(limits.timeout_s) + 1), str(limits.memory_mb), str(limits.file_kb),
        ]  # fmt: skip
        env = {"SYSTEMROOT": os.environ["SYSTEMROOT"]} if "SYSTEMROOT" in os.environ else {}
        started = time.perf_counter()
        timed_out = False
        with out_path.open("wb") as out, err_path.open("wb") as err:
            proc = subprocess.Popen(
                cmd,
                stdin=subprocess.PIPE,
                stdout=out,
                stderr=err,
                cwd=work,
                env=env,
                start_new_session=os.name == "posix",
            )
            try:
                proc.communicate(stdin.encode("utf-8"), timeout=limits.timeout_s)
            except subprocess.TimeoutExpired:
                timed_out = True
                _kill(proc)  # the whole process group, before the child is reaped
                proc.wait()
        duration_ms = (time.perf_counter() - started) * 1000

        limit = limits.output_kb * 1024
        stdout, out_cut = _read(out_path, limit)
        stderr, err_cut = _read(err_path, limit)
        over_file_limit = out_path.stat().st_size >= limits.file_kb * 1024

    error = None if timed_out else parse_error(stderr)
    status: RunStatus
    if timed_out:
        status = "timeout"
    elif over_file_limit:
        status = "output_limit"
    elif proc.returncode == 0:
        status = "ok"
    else:
        status = "error"
    return RunResult(
        status=status,
        stdout=stdout,
        stderr=stderr,
        exit_code=None if timed_out else proc.returncode,
        duration_ms=round(duration_ms, 1),
        truncated=out_cut or err_cut or over_file_limit,
        error=error,
    )
