"""Set up the desktop app's updates. See docs/RELEASING.md.

    python scripts/updates.py config KEY.pub [--test]    writes src-tauri/updater.json
    python scripts/updates.py manifest v0.9.1 FOLDER KEY.pub    writes FOLDER/latest.json

Installed apps read latest.json from the newest published release, and install only files
signed with the private half of the key. Uses only the standard library.
"""

from __future__ import annotations

import argparse
import base64
import json
import sys
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parent.parent
RELEASES = "https://github.com/Space-Paragon1/Offline-STEM-Tutor/releases"
TEST_PORT = 8765  # where scripts/smoke_update.py offers an update
PLATFORMS = {
    "darwin-aarch64": "*.app.tar.gz",
    "linux-x86_64": "*.deb",
    "windows-x86_64": "*-setup.exe",
}


def key_id(encoded: str) -> str:
    """Which key a public key or a signature belongs to, from its minisign header."""
    try:
        line = base64.b64decode(encoded.strip(), validate=True).decode().splitlines()[1]
        return base64.b64decode(line, validate=True)[2:10].hex()
    except (ValueError, IndexError) as e:
        raise SystemExit("That isn't a public key or signature from `tauri signer`.") from e


def config(key: str, test: bool) -> dict[str, Any]:
    key_id(key)
    updater: dict[str, Any] = {
        "pubkey": key,
        "endpoints": [f"{RELEASES}/latest/download/latest.json"],
    }
    if test:
        updater["endpoints"] = [f"http://127.0.0.1:{TEST_PORT}/latest.json"]
        updater["dangerousInsecureTransportProtocol"] = True
    return {"bundle": {"createUpdaterArtifacts": True}, "plugins": {"updater": updater}}


def manifest(tag: str, folder: Path, key: str) -> dict[str, Any]:
    platforms = {}
    for platform, pattern in PLATFORMS.items():
        files = list(folder.glob(pattern))
        if len(files) != 1:
            raise SystemExit(f"Expected one {pattern} for {platform}, found {len(files)}.")
        signature = files[0].with_name(files[0].name + ".sig")
        if not signature.is_file():
            raise SystemExit(f"{files[0].name} isn't signed.")
        text = signature.read_text("utf-8").strip()
        # Publishing this would leave every installed app unable to update.
        if key_id(text) != key_id(key):
            raise SystemExit(f"{files[0].name} was signed with a different key.")
        platforms[platform] = {
            "signature": text,
            "url": f"{RELEASES}/download/{tag}/{files[0].name}",
        }
    return {"version": tag.removeprefix("v"), "platforms": platforms}


def main(argv: list[str]) -> int:
    parser = argparse.ArgumentParser()
    commands = parser.add_subparsers(dest="command", required=True)
    p = commands.add_parser("config")
    p.add_argument("key", type=Path)
    p.add_argument("--test", action="store_true", help="look on this computer, for CI")
    p = commands.add_parser("manifest")
    p.add_argument("tag")
    p.add_argument("folder", type=Path)
    p.add_argument("key", type=Path)
    args = parser.parse_args(argv)
    key = args.key.read_text("utf-8").strip()
    if args.command == "config":
        out, content = ROOT / "src-tauri" / "updater.json", config(key, args.test)
    else:
        out, content = args.folder / "latest.json", manifest(args.tag, args.folder, key)
    out.write_text(json.dumps(content, indent=2) + "\n", "utf-8")
    print(f"Wrote {out}")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
