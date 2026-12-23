"""Check that every version number matches, and print the changelog for that version.

python scripts/release_notes.py v0.9.0
"""

from __future__ import annotations

import json
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent


def toml_version(path: str) -> str:
    match = re.search(r'^version = "(.+)"$', (ROOT / path).read_text("utf-8"), re.M)
    return match.group(1) if match else ""


def main(tag: str) -> int:
    lock = json.loads((ROOT / "package-lock.json").read_text("utf-8"))
    versions = {
        "package.json": json.loads((ROOT / "package.json").read_text("utf-8"))["version"],
        "package-lock.json": lock["version"],
        "backend/pyproject.toml": toml_version("backend/pyproject.toml"),
        "src-tauri/Cargo.toml": toml_version("src-tauri/Cargo.toml"),
    }
    wanted = tag.removeprefix("v")
    if wrong := {path: v for path, v in versions.items() if v != wanted}:
        print(f"These don't match {tag}: {wrong}", file=sys.stderr)
        return 1
    changelog = (ROOT / "CHANGELOG.md").read_text("utf-8")
    heading = rf"^## \[{re.escape(wanted)}\][^\n]*\n"
    section = re.search(heading + r"(.*?)(?=^## \[|\Z)", changelog, re.M | re.S)
    if section is None or not section.group(1).strip():
        print(f"CHANGELOG.md has nothing for {wanted}.", file=sys.stderr)
        return 1
    print(section.group(1).strip())
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1]))
