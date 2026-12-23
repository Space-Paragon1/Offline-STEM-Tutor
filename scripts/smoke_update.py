"""Check that an installed desktop app updates itself.

    python scripts/smoke_update.py <the installed program> <its backend folder> <the update>

Needs a build made with `scripts/updates.py config --test`. The update can be the same
version: this offers it as 99.0.0, after changing one installed file (`Lib/this.py`) that a
real update puts back. Uses only the standard library.
"""

from __future__ import annotations

import contextlib
import json
import os
import signal
import socket
import subprocess
import sys
import tempfile
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

from smoke_desktop import call, wait
from updates import PLATFORMS, TEST_PORT

MARK = b"\n# before the update\n"


def serve(package: Path) -> ThreadingHTTPServer:
    signature = package.with_name(package.name + ".sig").read_text("utf-8").strip()
    url = f"http://127.0.0.1:{TEST_PORT}/package"
    platforms = {name: {"signature": signature, "url": url} for name in PLATFORMS}
    offer = json.dumps({"version": "99.0.0", "platforms": platforms}).encode()

    class Handler(BaseHTTPRequestHandler):
        downloaded = False

        def do_GET(self) -> None:
            if self.path == "/latest.json" and Handler.downloaded:
                # Or the restarted app would install it again, and again.
                self.send_response(204)
                self.end_headers()
                return
            body = offer if self.path == "/latest.json" else package.read_bytes()
            Handler.downloaded = self.path == "/package"
            self.send_response(200)
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

    server = ThreadingHTTPServer(("127.0.0.1", TEST_PORT), Handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    return server


def running(program: str) -> bool:
    """Whether Windows runs a program with this file name."""
    name = Path(program).name
    command = ["tasklist", "/NH", "/FI", f"IMAGENAME eq {name}"]
    return name in subprocess.run(command, capture_output=True, text=True, check=True).stdout


def main(program: str, backend: Path, package: Path) -> int:
    windows = sys.platform == "win32"
    installed = backend / ("Lib" if windows else "lib/python3.12") / "this.py"
    if windows or os.access(installed, os.W_OK):
        installed.write_bytes(installed.read_bytes() + MARK)
    else:  # Linux, where the package belongs to root
        tee = ["sudo", "tee", "-a", str(installed)]
        subprocess.run(tee, input=MARK, check=True, stdout=subprocess.DEVNULL)
    assert installed.read_bytes().endswith(MARK)

    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        port = s.getsockname()[1]

    def up() -> bool:
        try:
            return bool(call(f"http://127.0.0.1:{port}", "/v1/health")["ok"])
        except OSError:
            return False

    def replaced() -> bool:
        try:
            return not installed.read_bytes().endswith(MARK)
        except OSError:  # being replaced right now
            return False

    server = serve(package)
    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as data:
        env = {
            **os.environ,
            "STEM_TUTOR_DESKTOP_PORT": str(port),
            "STEM_TUTOR_DATA_DIR": data,
            "STEM_TUTOR_DESKTOP_UPDATE": "1",
        }
        # Its own group, which the restarted app joins, so that both can be stopped.
        app = subprocess.Popen([program], env=env, start_new_session=not windows)
        try:
            wait("the app installs the update", 240, replaced)
            wait("the old app closes", 60, lambda: app.poll() is not None)
            if windows:  # where the installer starts it, after replacing the last file
                wait("the installer starts the new app", 120, lambda: running(program))
            wait("the new app starts its backend", 90, up)
        finally:
            if windows:
                subprocess.run(["taskkill", "/F", "/IM", Path(program).name], check=False)
            else:
                with contextlib.suppress(ProcessLookupError):
                    os.killpg(app.pid, signal.SIGKILL)
            server.shutdown()
        wait("the backend stops with the app", 15, lambda: not up())
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1], Path(sys.argv[2]), Path(sys.argv[3])))
