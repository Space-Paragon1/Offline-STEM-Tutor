"""Put a self-contained Python with the backend into src-tauri/backend for the desktop app.

    python scripts/bundle_backend.py

Why not PyInstaller: the math tools and the code runner start `sys.executable` with their
own flags, and students' programs may import any of the standard library. A real Python
does all of that without special cases. It comes from python-build-standalone, whose
builds work from any folder.

Uses only the standard library.
"""

from __future__ import annotations

import hashlib
import platform
import shutil
import subprocess
import sys
import tarfile
import tempfile
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
OUT = ROOT / "src-tauri" / "backend"

PYTHON = "3.12"
RELEASE = "20261215"
BUILD = f"cpython-3.12.16+{RELEASE}"
URL = "https://github.com/astral-sh/python-build-standalone/releases/download"
# Intel Macs are missing because llama-cpp-python has no ready-made build for them.
TARGETS = {
    ("Darwin", "arm64"): (
        "aarch64-apple-darwin",
        "608715a9847420a9928bdf8d2fb8138b85fdd688880a5f957c25513160597255",
    ),
    ("Windows", "AMD64"): (
        "x86_64-pc-windows-msvc",
        "51ce1061f62891598a63d3adefd55d4e6381ac82f2d2dbc7fe352511789831da",
    ),
    ("Linux", "x86_64"): (
        "x86_64-unknown-linux-gnu",
        "482ab7e324d42b0701f9ae88a8a86e9591b84a9a89d69e91d760796474609aad",
    ),
}
LLAMA_INDEX = "https://abetlen.github.io/llama-cpp-python/whl/cpu"

# Parts of Python that a server and a console program can't use, relative to its library.
UNUSED = ("test", "idlelib", "tkinter", "turtledemo", "ensurepip", "lib2to3")


def download(target: str, sha256: str, folder: Path) -> Path:
    name = f"{BUILD}-{target}-install_only_stripped.tar.gz"
    path = folder / name
    print(f"Downloading {name}", flush=True)
    with urllib.request.urlopen(f"{URL}/{RELEASE}/{name}") as response, path.open("wb") as f:
        shutil.copyfileobj(response, f)
    if hashlib.sha256(path.read_bytes()).hexdigest() != sha256:
        raise SystemExit(f"{name} doesn't match its expected checksum.")
    return path


def python_path(home: Path) -> Path:
    """Keep in step with `python` in src-tauri/src/lib.rs."""
    return home / "python.exe" if sys.platform == "win32" else home / "bin" / f"python{PYTHON}"


def library(home: Path) -> Path:
    return home / "Lib" if sys.platform == "win32" else home / "lib" / f"python{PYTHON}"


def run(*command: str | Path) -> None:
    subprocess.run([str(c) for c in command], check=True)


def install(home: Path, work: Path) -> None:
    python = python_path(home)
    pip = (python, "-I", "-m", "pip", "--disable-pip-version-check")
    run(*pip, "wheel", "--quiet", "--no-deps", "--wheel-dir", work, ROOT / "backend")
    (wheel,) = work.glob("stem_tutor-*.whl")
    # Only ready-made packages: compiling here would tie the app to this computer.
    run(
        *pip, "install", "--quiet", "--no-compile", "--only-binary", ":all:",
        "--extra-index-url", LLAMA_INDEX, f"{wheel}[llm,structures]",
    )  # fmt: skip
    run(*pip, "uninstall", "--quiet", "--yes", "pip")


def trim(home: Path) -> None:
    lib = library(home)
    for folder in [
        *(lib / name for name in UNUSED),
        *(lib / "site-packages" / "sympy").rglob("tests"),
        *(home / name for name in ("include", "share", "tcl", "Scripts")),
        *(home / "lib").glob("t[ck]l*"),
    ]:
        if folder.is_dir():
            shutil.rmtree(folder)
    # Installers don't all keep symbolic links, and nothing here needs them.
    for path in list(home.rglob("*")):
        if path.is_symlink():
            path.unlink()


def main() -> int:
    system = (platform.system(), platform.machine())
    if system not in TARGETS:
        raise SystemExit(f"No desktop build for {' '.join(system)}.")
    with tempfile.TemporaryDirectory() as tmp:
        work = Path(tmp)
        with tarfile.open(download(*TARGETS[system], work)) as archive:
            archive.extractall(work, filter="tar")
        home = work / "python"
        install(home, work)
        trim(home)
        # The app's folder may be read-only, so compile now. "unchecked-hash" because
        # installers change the modification times that Python would otherwise compare. -f
        # because the standard library comes with files that do compare them: Python would
        # rewrite those inside the app, which breaks its signature on macOS.
        run(
            python_path(home), "-I", "-m", "compileall", "-q", "-f", "-j", "0",
            "--invalidation-mode", "unchecked-hash", library(home),
        )  # fmt: skip
        if OUT.exists():
            shutil.rmtree(OUT)
        shutil.move(home, OUT)
    # From its final place, so this also proves that it can be moved.
    check = "import llama_cpp, rdkit, stem_tutor; print('stem-tutor', stem_tutor.__version__)"
    run(python_path(OUT), "-I", "-B", "-c", check)
    size = sum(f.stat().st_size for f in OUT.rglob("*") if f.is_file())
    print(f"{OUT.relative_to(ROOT)}: {size / 1e6:.0f} MB")
    return 0


if __name__ == "__main__":
    sys.exit(main())
