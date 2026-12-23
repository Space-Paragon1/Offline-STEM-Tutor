"""Start an installed desktop app, use its backend, and check nothing is left running.

    python scripts/smoke_desktop.py <the installed program>

Uses only the standard library.
"""

from __future__ import annotations

import json
import os
import socket
import subprocess
import sys
import tempfile
import time
import urllib.request
from typing import Any


def call(base: str, path: str, body: dict[str, Any] | None = None) -> Any:
    request = urllib.request.Request(
        base + path,
        data=None if body is None else json.dumps(body).encode(),
        headers={"Content-Type": "application/json"},
    )
    with urllib.request.urlopen(request, timeout=60) as response:
        return json.load(response)


def wait(what: str, seconds: float, done: Any) -> None:
    deadline = time.monotonic() + seconds
    while not done():
        if time.monotonic() > deadline:
            raise SystemExit(f"FAILED: {what} after {seconds:.0f} s")
        time.sleep(0.25)
    took = seconds - (deadline - time.monotonic())
    print(f"ok: {what} ({took:.1f} s)", flush=True)


def main(command: list[str]) -> int:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        port = s.getsockname()[1]
    base = f"http://127.0.0.1:{port}"

    def up() -> bool:
        try:
            return bool(call(base, "/v1/health")["ok"])
        except OSError:
            return False

    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as data:
        env = {**os.environ, "STEM_TUTOR_DESKTOP_PORT": str(port), "STEM_TUTOR_DATA_DIR": data}
        app = subprocess.Popen(command, env=env)
        try:
            wait("the app starts its backend", 90, lambda: up() or app.poll() is not None)
            if app.poll() is not None:
                raise SystemExit(f"FAILED: the app stopped with exit code {app.returncode}")
            question = {"question": "What is the molar mass of H2O?", "subject": "chem"}
            assert "18.0" in call(base, "/v1/ask", question)["answer"]
            # These two start further Python processes from inside the app.
            question = {"question": "What is the derivative of x^2 sin(x)?", "subject": "math"}
            assert call(base, "/v1/ask", question)["route"].startswith("tool:")
            code = "import statistics, sqlite3\nprint(statistics.mean([2, 4]))"
            ran = call(base, "/v1/run", {"code": code})
            assert ran["stdout"].strip() == "3", ran
            print("ok: chemistry, math and the code runner work")
            models = call(base, "/v1/models")
            assert models["runtime_installed"] is True
            print("ok: llama.cpp is included")
            time.sleep(3)
            assert app.poll() is None, "the app stopped by itself"
        finally:
            app.kill()  # as a crash would; closing normally asks the backend to stop too
            app.wait()
        wait("the backend stops with the app", 15, lambda: not up())
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
