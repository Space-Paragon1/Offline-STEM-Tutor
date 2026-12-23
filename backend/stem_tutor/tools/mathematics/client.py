"""Runs math in a separate process, with a time limit.

SymPy can take minutes on an innocent-looking integral, and a Python thread
can't be stopped. A process can. It is started on first use and kept, because
importing SymPy takes about half a second; it also keeps SymPy's memory out of
the server. If a request runs too long, the process is killed and the next
request starts a new one.
"""

from __future__ import annotations

import atexit
import contextlib
import json
import logging
import subprocess
import sys
import threading
from typing import Any

from stem_tutor.tools.base import ToolResult

log = logging.getLogger(__name__)

TIMEOUT_S = 10.0
STARTUP_S = 20.0  # extra time for the first request on a slow disk


class MathWorker:
    def __init__(self, timeout: float = TIMEOUT_S, startup: float = STARTUP_S) -> None:
        self.timeout = timeout
        self.startup = startup
        self._proc: subprocess.Popen[str] | None = None
        self._lock = threading.Lock()

    def _start(self) -> subprocess.Popen[str]:
        return subprocess.Popen(
            # -B: the desktop app's signature breaks if Python writes files next to its modules.
            [sys.executable, "-I", "-B", "-X", "utf8", "-m", "stem_tutor.tools.mathematics.worker"],
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            stderr=subprocess.DEVNULL,
            text=True,
            encoding="utf-8",
        )

    def call(self, op: str, **args: Any) -> ToolResult:
        """Run one operation. Raises ``ValueError`` with a message for the student."""
        request = json.dumps({"op": op, "args": args}) + "\n"
        with self._lock:
            fresh = self._proc is None or self._proc.poll() is not None
            if fresh:
                self._stop()
                self._proc = self._start()
            proc = self._proc
            assert proc is not None
            assert proc.stdin is not None
            assert proc.stdout is not None
            timed_out = threading.Event()

            def expire() -> None:
                timed_out.set()
                proc.kill()  # unblocks readline() below

            timer = threading.Timer(self.timeout + (self.startup if fresh else 0), expire)
            timer.daemon = True
            timer.start()
            try:
                proc.stdin.write(request)
                proc.stdin.flush()
                line = proc.stdout.readline()
            except OSError:
                line = ""
            finally:
                timer.cancel()
            if not line.endswith("\n"):
                self._stop()
                if timed_out.is_set():
                    raise ValueError(
                        "That took too long to work out, so I stopped. Try a simpler expression."
                    )
                log.error("The math worker exited unexpectedly while running %s", op)
                raise ValueError("The math engine stopped unexpectedly. Please try again.")
        response = json.loads(line)
        if "error" in response:
            if detail := response.get("detail"):
                log.warning("Math %s failed: %s", op, detail)
            raise ValueError(response["error"])
        return ToolResult(response["answer"], data=response["data"])

    def _stop(self) -> None:
        proc, self._proc = self._proc, None
        if proc is None:
            return
        proc.kill()
        proc.wait()
        for pipe in (proc.stdin, proc.stdout):
            if pipe is not None:
                with contextlib.suppress(OSError):  # unsent data for a process that's gone
                    pipe.close()

    def close(self) -> None:
        with self._lock:
            self._stop()


WORKER = MathWorker()
atexit.register(WORKER.close)
