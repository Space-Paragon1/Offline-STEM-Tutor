"""Command-line interface: ``stem-tutor <command>``; run with ``--help`` for the list."""

from __future__ import annotations

import argparse
import sys
from collections.abc import Sequence
from pathlib import Path
from typing import TYPE_CHECKING

from stem_tutor import __version__
from stem_tutor.config import get_settings
from stem_tutor.core.prompts import PROMPT_VERSIONS
from stem_tutor.core.types import Mode, Subject
from stem_tutor.log import configure_logging

if TYPE_CHECKING:
    from stem_tutor.learning import Learning


def _serve(args: argparse.Namespace) -> int:
    import uvicorn

    s = get_settings()
    host, port = args.host or s.host, args.port or s.port
    if s.ui_dir is not None and (s.ui_dir / "index.html").is_file():
        print(f"Offline STEM Tutor: http://{'localhost' if host == '0.0.0.0' else host}:{port}")
    if args.exit_with_parent:
        return _serve_for_app(host, port, s.log_level.lower())
    uvicorn.run(
        "stem_tutor.api.app:create_app",
        factory=True,
        host=host,
        port=port,
        reload=args.reload,
        log_level=s.log_level.lower(),
    )
    return 0


def _wait_until_stdin_closes() -> None:
    if sys.platform != "win32":
        sys.stdin.buffer.read()
        return
    # On Windows a waiting read locks the pipe, and loading a library (NumPy, llama.cpp)
    # looks at standard input too. Both would hang, so check without reading.
    import ctypes
    import msvcrt
    import time

    peek = ctypes.WinDLL("kernel32").PeekNamedPipe
    peek.argtypes = [ctypes.c_void_p, ctypes.c_void_p, ctypes.c_ulong, *[ctypes.c_void_p] * 3]
    handle = msvcrt.get_osfhandle(sys.stdin.fileno())
    while peek(handle, None, 0, None, None, None):  # fails once the other end is closed
        time.sleep(0.25)


def _serve_for_app(host: str, port: int, log_level: str) -> int:
    """Serve until standard input closes.

    The desktop app holds the other end, and the system closes it however the app ends,
    even in a crash, so the server never stays behind on its own.
    """
    import os
    import threading

    import uvicorn

    server = uvicorn.Server(
        uvicorn.Config(
            "stem_tutor.api.app:create_app",
            factory=True,
            host=host,
            port=port,
            log_level=log_level,
            timeout_graceful_shutdown=2,  # an answer may be streaming to a closed window
        )
    )

    def wait_for_parent() -> None:
        _wait_until_stdin_closes()
        server.should_exit = True

    threading.Thread(target=wait_for_parent, name="parent-watcher", daemon=True).start()
    server.run()
    sys.stdout.flush()
    sys.stderr.flush()
    # A thread may still be inside the model, and a normal exit would wait for it.
    os._exit(0 if server.started else 1)


def _ingest(_: argparse.Namespace) -> int:
    from stem_tutor.api.app import build_encoder, build_library
    from stem_tutor.learning import BUILTIN_PACKS_DIR, QuestionBank
    from stem_tutor.rag.hybrid import HybridRetriever

    s = get_settings()
    bank = QuestionBank.load(BUILTIN_PACKS_DIR, s.packs_dir)
    library, _changed = build_library(s, bank)
    retriever = HybridRetriever(s.index_dir, build_encoder(s))
    count = retriever.rebuild(library.folders, s.chunk_size, s.chunk_overlap)
    print(f"Indexed {count} chunks from {', '.join(map(str, library.folders))}")
    return 0


def _ask(args: argparse.Namespace) -> int:
    from stem_tutor.api.app import build_tutor

    tutor = build_tutor(get_settings())
    question = " ".join(args.question)
    if args.subject:
        subject = Subject(args.subject)
    else:
        subject = tutor.tools.guess_subject(question) or Subject.CS
        print(f"Subject: {subject.value} (choose another with --subject)", file=sys.stderr)
    result = tutor.ask(question, subject, Mode(args.mode))
    print(result.answer)
    if result.citations:
        print("\nSources:")
        for number, c in enumerate(result.citations, 1):
            page = f" p.{c.page}" if c.page else ""
            print(f"  {number}. {c.source}{page}")
    print(f"\n[{result.route} · {result.latency_ms:.0f} ms]", file=sys.stderr)
    return 0


def _tools(args: argparse.Namespace) -> int:
    import json

    from stem_tutor.tools.base import ToolError, UnknownToolError, default_registry
    from stem_tutor.tools.testing import check_tool

    registry = default_registry()
    if args.call:
        try:
            arguments = json.loads(args.args)
            result = registry.call(args.call, arguments)
        except json.JSONDecodeError as e:
            print(f"--args isn't valid JSON: {e}", file=sys.stderr)
            return 2
        except UnknownToolError:
            hint = "Run `stem-tutor tools` for the list."
            print(f"No tool named {args.call!r}. {hint}", file=sys.stderr)
            return 2
        except ToolError as e:
            print(e, file=sys.stderr)
            return 1
        print(result.answer)
        if result.data:
            print("\n" + json.dumps(dict(result.data), indent=2, ensure_ascii=False))
        return 0

    status = 0
    for tool in registry:
        subjects = ", ".join(sorted(s.value for s in tool.subjects))
        print(f"{tool.name:<18} [{subjects}] {tool.description}")
        if args.check:
            for problem in check_tool(tool):
                print(f"  ✗ {problem}")
                status = 1
    if args.check and status == 0:
        print(f"\n✓ All {len(registry)} tools pass the plugin checks.")
    return status


def _mcp(_: argparse.Namespace) -> int:
    from stem_tutor.mcp.server import main as serve_mcp

    return serve_mcp(get_settings())


def _models(args: argparse.Namespace) -> int:
    from stem_tutor.llm import create_provider
    from stem_tutor.llm.selection import ModelSelection
    from stem_tutor.models import ModelError, ModelManager

    s = get_settings()
    manager = ModelManager(
        create_provider(s), s.models_dir, ModelSelection(s.model_selection_path), load_models=False
    )
    try:
        if args.download:
            manager.start_download(args.download)
            try:
                while (state := manager.download) is not None and state.running:
                    done = 100 * state.received_bytes // state.total_bytes
                    print(f"\r{state.status} {done}%   ", end="", file=sys.stderr, flush=True)
                    manager.wait(0.5)
            except KeyboardInterrupt:
                manager.cancel_download()
                manager.wait()
            print(file=sys.stderr)
            state = manager.download
            if state is None or state.status != "done":
                message = (state and state.error) or "Stopped. Run it again to continue."
                print(message, file=sys.stderr)
                return 1
        if args.use:
            manager.activate(args.use)
    except ModelError as e:
        print(e, file=sys.stderr)
        return 2
    for m in manager.models():
        mark = "*" if m.active else " "
        where = "installed" if m.installed else f"{m.size_bytes / 1e9:.1f} GB"
        best = "  (recommended for this computer)" if m.recommended else ""
        print(f"{mark} {m.id or '-':<14} {where:<10} {m.filename}{best}")
    return 0


def _eval(args: argparse.Namespace) -> int:
    import json

    from stem_tutor.api.app import build_encoder
    from stem_tutor.evals import runner
    from stem_tutor.llm import create_provider

    s = get_settings()
    llm, encoder = create_provider(s), build_encoder(s)
    suites = args.suite or runner.SUITES
    if args.compare:
        reports = {
            version: runner.run(
                s.model_copy(update={"prompt_version": version}), llm, encoder, suites
            )
            for version in args.compare
        }
        if not runner.has_real_model(llm):
            print("Comparing prompts needs a language model: stem-tutor models", file=sys.stderr)
            return 2
        print(runner.format_comparison(reports))
        output: object = {v: runner.to_json(r) for v, r in reports.items()}
        failed: list[str] = []
    else:
        report = runner.run(s, llm, encoder, suites)
        print(runner.format_report(report))
        output = runner.to_json(report)
        failed = runner.below_threshold(report, runner.load_thresholds()) if args.check else []
    if args.json:
        Path(args.json).write_text(json.dumps(output, indent=2, ensure_ascii=False), "utf-8")
    for problem in failed:
        print(f"✗ {problem}", file=sys.stderr)
    if args.check and not failed:
        print("\n✓ Every score is at or above its minimum.")
    return 1 if failed else 0


def _bench(args: argparse.Namespace) -> int:
    import json

    from stem_tutor.evals import bench
    from stem_tutor.llm import create_provider

    s = get_settings()
    report = bench.run(s, create_provider(s), args.rounds, args.model_runs)
    print(bench.format_report(report))
    if args.json:
        Path(args.json).write_text(json.dumps(report.to_json(), indent=2), "utf-8")
    return 0


def _teacher_code(args: argparse.Namespace) -> int:
    from stem_tutor.api.classroom import teacher_code

    print(teacher_code(get_settings(), new=args.new))
    return 0


def _learning() -> Learning:
    from stem_tutor.learning import BUILTIN_PACKS_DIR, Learning, QuestionBank
    from stem_tutor.storage.learning import LearningStore

    s = get_settings()
    return Learning(QuestionBank.load(BUILTIN_PACKS_DIR, s.packs_dir), LearningStore(s.db_path))


def _practice(args: argparse.Namespace) -> int:
    from stem_tutor.learning import UnknownSkillError
    from stem_tutor.learning.models import MultipleChoice, Numeric

    learning = _learning()
    try:
        questions = learning.quiz(Subject(args.subject), args.skill, args.count)
    except UnknownSkillError:
        print(f"Unknown skill {args.skill!r}. See: stem-tutor progress", file=sys.stderr)
        return 2
    score = 0
    for i, q in enumerate(questions, 1):
        print(f"\nQuestion {i}/{len(questions)} · {learning.bank.skills[q.skill].name}")
        print(q.prompt)
        if isinstance(q, MultipleChoice):
            for letter, option in zip("abcdef", q.options, strict=False):
                print(f"  {letter}) {option}")
        elif isinstance(q, Numeric) and q.unit:
            print(f"  (answer in {q.unit})")
        try:
            answer = input("> ")
        except EOFError:
            print()
            break
        result = learning.answer(q.id, answer)
        score += result.grade.correct
        mark = "✓" if result.grade.correct else "✗"
        print(f"{mark} {result.grade.feedback}")
        if not result.grade.correct:
            print(f"  Expected: {result.grade.expected}")
        if result.question.explanation:
            print(f"  {result.question.explanation}")
        if result.mastery_before is not None and result.progress is not None:
            before, after = round(result.mastery_before * 100), round(result.progress.mastery * 100)
            print(f"  Mastery: {before}% → {after}%")
    print(f"\nScore: {score}/{len(questions)}")
    return 0


def _progress(args: argparse.Namespace) -> int:
    p = _learning().progress(Subject(args.subject) if args.subject else None)
    print(f"{'Skill':<26}{'Mastery':>8}{'Tried':>7}  Status")
    for s in p.skills:
        print(f"{s.skill.name:<26}{round(s.mastery * 100):>7}%{s.attempts:>7}  {s.status}")
    accuracy = f"{round(p.correct / p.attempts * 100)}%" if p.attempts else "–"
    print(f"\nAttempts: {p.attempts} · accuracy {accuracy} · streak {p.streak_days} day(s)")
    print(f"Next: {p.suggestion.reason}")
    return 0


def _packs(args: argparse.Namespace) -> int:
    from stem_tutor.learning import PackError, load_pack

    if args.validate:
        status = 0
        for path in args.validate:
            try:
                pack = load_pack(Path(path))
            except PackError as e:
                print(f"✗ {e}", file=sys.stderr)
                status = 1
                continue
            print(f"✓ {pack.id} {pack.version}: {len(pack.skills)} skills, "
                  f"{len(pack.questions)} questions")  # fmt: skip
        return status
    bank = _learning().bank
    for pack in bank.packs.values():
        print(f"{pack.id:<20} {pack.version:<8} {pack.name}")
    return 0


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="stem-tutor", description=__doc__)
    parser.add_argument("--version", action="version", version=f"%(prog)s {__version__}")
    sub = parser.add_subparsers(dest="command", required=True)

    p = sub.add_parser("serve", help="Run the HTTP API")
    p.add_argument("--host")
    p.add_argument("--port", type=int)
    p.add_argument("--reload", action="store_true", help="Restart on code changes (dev)")
    p.add_argument(
        "--exit-with-parent",
        action="store_true",
        help="Stop when standard input closes (used by the desktop app)",
    )
    p.set_defaults(func=_serve)

    p = sub.add_parser("ingest", help="Index the documents in the docs folder")
    p.set_defaults(func=_ingest)

    p = sub.add_parser("ask", help="Ask a single question from the terminal")
    p.add_argument("question", nargs="+")
    p.add_argument(
        "-s",
        "--subject",
        choices=[s.value for s in Subject],
        help="Default: the subject of the tool that fits the question, otherwise cs",
    )
    p.add_argument("-m", "--mode", choices=[m.value for m in Mode], default="explain")
    p.set_defaults(func=_ask)

    p = sub.add_parser("practice", help="Answer a short auto-graded quiz in the terminal")
    p.add_argument("-s", "--subject", choices=[s.value for s in Subject], default="cs")
    p.add_argument("--skill", help="Practise one skill (default: a mix of due and weak skills)")
    p.add_argument("-n", "--count", type=int, default=5)
    p.set_defaults(func=_practice)

    p = sub.add_parser("progress", help="Show mastery per skill")
    p.add_argument("-s", "--subject", choices=[s.value for s in Subject])
    p.set_defaults(func=_progress)

    p = sub.add_parser("packs", help="List curriculum packs, or validate pack files")
    p.add_argument("--validate", nargs="+", metavar="FILE", help="Check pack JSON files")
    p.set_defaults(func=_packs)

    p = sub.add_parser("tools", help="List the available tools, including plugins")
    p.add_argument("--check", action="store_true", help="Check each tool against the contract")
    p.add_argument("--call", metavar="NAME", help="Run one tool with --args")
    p.add_argument("--args", default="{}", help="JSON arguments for --call")
    p.set_defaults(func=_tools)

    p = sub.add_parser("models", help="List, download and choose language models")
    p.add_argument("--download", metavar="ID", help="Download a model from the list")
    p.add_argument("--use", metavar="FILE", help="Use this installed model from now on")
    p.set_defaults(func=_models)

    p = sub.add_parser("eval", help="Score the tutor on golden questions")
    p.add_argument(
        "--suite",
        action="append",
        choices=["routing", "retrieval", "attribution", "safety", "answers", "injection"],
        help="Run only this suite (repeatable)",
    )
    group = p.add_mutually_exclusive_group()
    group.add_argument("--check", action="store_true", help="Fail if a score is below its minimum")
    group.add_argument(
        "--compare",
        nargs="+",
        choices=list(PROMPT_VERSIONS),
        metavar="VERSION",
        help=f"Compare prompt versions: {', '.join(PROMPT_VERSIONS)}",
    )
    p.add_argument("--json", metavar="FILE", help="Also write the results to a file")
    p.set_defaults(func=_eval)

    p = sub.add_parser("bench", help="Measure speed and memory on this computer")
    p.add_argument("--rounds", type=int, default=20, help="Repeats of the tool questions")
    p.add_argument("--model-runs", type=int, default=5, help="Answers to time with the model")
    p.add_argument("--json", metavar="FILE", help="Also write the results to a file")
    p.set_defaults(func=_bench)

    p = sub.add_parser("teacher-code", help="Show the code for the teacher's page (classroom)")
    p.add_argument("--new", action="store_true", help="Replace it, which logs everyone out")
    p.set_defaults(func=_teacher_code)

    p = sub.add_parser("mcp", help="Serve the tools to MCP clients over stdio")
    p.set_defaults(func=_mcp)
    return parser


def main(argv: Sequence[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    configure_logging(get_settings().log_level)
    code: int = args.func(args)
    return code


if __name__ == "__main__":  # pragma: no cover
    raise SystemExit(main())
