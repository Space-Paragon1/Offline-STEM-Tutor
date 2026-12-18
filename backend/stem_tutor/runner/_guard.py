"""Runs a student's ``main.py`` with resource limits and an audit hook.

Started by :mod:`stem_tutor.runner.sandbox` as::

    python -I -X utf8 _guard.py WORKDIR CPU_SECONDS MEMORY_MB FILE_KB

This file must only import the standard library: it runs in a fresh interpreter
in isolated mode, before the student's code.

The limits stop honest mistakes (an infinite loop, a fork bomb, filling the
disk, deleting the wrong file) and keep code away from the network and from
files outside Python and the work folder. Audit hooks are not a security
boundary against code written to escape them: see docs/ARCHITECTURE.md.
"""

from __future__ import annotations

import builtins
import contextlib
import os
import sys
import traceback
from collections.abc import Callable

BLOCKED_PREFIXES = (
    "socket.",
    "subprocess.",
    "os.system",
    "os.exec",
    "os.spawn",
    "os.posix_spawn",
    "os.fork",
    "os.forkpty",
    "os.kill",
    "os.killpg",
    "pty.",
    "ctypes.",
    "webbrowser.",
    "winreg.",
    "_winapi.",
    "sys.addaudithook",
    "sys.setprofile",
    "sys.settrace",
)
# Events whose path arguments change the file system.
MUTATING = {
    "os.remove", "os.rmdir", "os.rename", "os.mkdir", "os.chmod", "os.chown",
    "os.link", "os.symlink", "os.truncate", "os.utime", "os.chflags", "os.lchflags",
    "os.setxattr", "os.removexattr", "shutil.rmtree", "shutil.copyfile", "shutil.copymode",
    "shutil.copystat", "shutil.move", "shutil.chown", "shutil.unpack_archive",
}  # fmt: skip
WRITE_FLAGS = os.O_WRONLY | os.O_RDWR | os.O_CREAT | os.O_APPEND | os.O_TRUNC
EXTRA_READ_ROOTS = ("/dev/null", "/dev/urandom", "/usr/share/zoneinfo")

WHAT = {
    "socket": "use the network",
    "subprocess": "start other programs",
    "os": "start or stop other programs",
    "pty": "start other programs",
    "ctypes": "load native libraries",
}


def _limit(cpu_s: int, memory_mb: int, file_kb: int) -> None:
    try:
        import resource
    except ImportError:  # Windows: only the wall-clock timeout applies
        return

    def setlimit(kind: int, soft: int, hard: int | None = None) -> None:
        # Some limits aren't supported everywhere (RLIMIT_AS on macOS, for one).
        with contextlib.suppress(ValueError, OSError):
            resource.setrlimit(kind, (soft, soft if hard is None else hard))

    setlimit(resource.RLIMIT_CPU, cpu_s, cpu_s + 1)
    setlimit(resource.RLIMIT_FSIZE, file_kb * 1024)
    setlimit(resource.RLIMIT_CORE, 0)
    if sys.platform.startswith("linux"):
        setlimit(resource.RLIMIT_AS, memory_mb * 1024 * 1024)
    if sys.platform == "darwin":
        # No new processes. (On Linux this limit also counts threads, so there the
        # audit hook alone blocks fork and exec.)
        setlimit(resource.RLIMIT_NPROC, 0)


def _real(path: object) -> str | None:
    """The resolved path, or None for a file descriptor or anything else."""
    if not isinstance(path, (str, bytes, os.PathLike)):
        return None
    return os.path.realpath(os.fsdecode(path))


def _inside(path: str, roots: tuple[str, ...]) -> bool:
    return any(path == r or path.startswith(r.rstrip(os.sep) + os.sep) for r in roots)


def _make_hook(
    workdir: str, read_roots: tuple[str, ...]
) -> Callable[[str, tuple[object, ...]], None]:
    write_roots = (workdir,)

    def hook(event: str, args: tuple[object, ...]) -> None:
        if event.startswith(BLOCKED_PREFIXES):
            what = WHAT.get(event.split(".")[0], f"do that ({event})")
            raise PermissionError(f"The practice runner doesn't let code {what}.")
        if event == "open":
            path, mode, flags = [*args, None, None, None][:3]
            real = _real(path)
            if real is None:
                return
            writing = (isinstance(mode, str) and any(c in mode for c in "wax+")) or (
                isinstance(flags, int) and bool(flags & WRITE_FLAGS)
            )
            if writing and not _inside(real, write_roots):
                raise PermissionError(
                    f"The practice runner only lets code write files in its own folder, not {path}."
                )
            if not writing and not _inside(real, read_roots):
                raise PermissionError(
                    "The practice runner only lets code read its own folder and Python's "
                    f"libraries, not {path}."
                )
        elif event in MUTATING:
            for arg in args:
                real = _real(arg)
                if real is not None and not _inside(real, write_roots):
                    raise PermissionError(
                        f"The practice runner only lets code change files in its own folder, "
                        f"not {arg}."
                    )

    return hook


def _print_error(exc: BaseException) -> None:
    te = traceback.TracebackException.from_exception(exc)
    student = [f for f in te.stack if f.filename == "main.py"]
    te.stack = traceback.StackSummary.from_list(student or list(te.stack))
    sys.stderr.write("".join(te.format()))
    sys.stderr.flush()


def main() -> int:
    workdir, cpu_s, memory_mb, file_kb = sys.argv[1], *map(int, sys.argv[2:5])
    workdir = os.path.realpath(workdir)
    with open(os.path.join(workdir, "main.py"), encoding="utf-8") as f:
        source = f.read()
    read_roots = tuple(
        sorted({os.path.realpath(p) for p in sys.path if p} | {workdir, *EXTRA_READ_ROOTS})
    )
    os.chdir(workdir)
    sys.argv = ["main.py"]
    _limit(cpu_s, memory_mb, file_kb)

    try:
        code = compile(source, "main.py", "exec")
    except (SyntaxError, ValueError) as e:
        _print_error(e)
        return 1

    namespace = {"__name__": "__main__", "__file__": "main.py", "__builtins__": builtins}
    sys.addaudithook(_make_hook(workdir, read_roots))
    try:
        exec(code, namespace)
    except SystemExit as e:
        if e.code is None or isinstance(e.code, int):
            return e.code or 0
        print(e.code, file=sys.stderr)
        return 1
    except BaseException as e:
        _print_error(e)
        return 1
    finally:
        with contextlib.suppress(OSError):  # e.g. the output size limit was hit
            sys.stdout.flush()
    return 0


if __name__ == "__main__":
    sys.exit(main())
