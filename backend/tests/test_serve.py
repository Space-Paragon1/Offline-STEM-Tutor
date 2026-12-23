"""`serve --exit-with-parent`, which the desktop app relies on to leave nothing running."""

from __future__ import annotations

import os
import socket
import subprocess
import sys
import time
import urllib.request
from pathlib import Path


def test_the_server_stops_when_the_app_goes_away(tmp_path: Path) -> None:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        port = s.getsockname()[1]
    env = {
        **os.environ,
        "STEM_TUTOR_LLM_PROVIDER": "fake",
        "STEM_TUTOR_ENABLE_VECTOR_SEARCH": "false",
        "STEM_TUTOR_DATA_DIR": str(tmp_path),
    }
    command = [sys.executable, "-m", "stem_tutor.cli", "serve", "--port", str(port)]
    with subprocess.Popen(
        [*command, "--exit-with-parent"],
        stdin=subprocess.PIPE,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
        env=env,
    ) as server:
        try:
            deadline = time.monotonic() + 30
            while True:
                try:
                    with urllib.request.urlopen(f"http://127.0.0.1:{port}/v1/health") as r:
                        assert r.status == 200
                    break
                except OSError:
                    assert server.poll() is None, "the server stopped by itself"
                    assert time.monotonic() < deadline, "the server didn't start"
                    time.sleep(0.05)
            assert server.stdin is not None
            server.stdin.close()
            assert server.wait(timeout=10) == 0
        finally:
            server.kill()
