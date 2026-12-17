"""Command-line interface: ``stem-tutor serve | ingest | ask | tools``."""

from __future__ import annotations

import argparse
import sys
from collections.abc import Sequence

from stem_tutor import __version__
from stem_tutor.config import get_settings
from stem_tutor.core.types import Mode, Subject
from stem_tutor.log import configure_logging


def _serve(args: argparse.Namespace) -> int:
    import uvicorn

    s = get_settings()
    uvicorn.run(
        "stem_tutor.api.app:create_app",
        factory=True,
        host=args.host or s.host,
        port=args.port or s.port,
        reload=args.reload,
        log_level=s.log_level.lower(),
    )
    return 0


def _ingest(_: argparse.Namespace) -> int:
    from stem_tutor.api.app import build_encoder
    from stem_tutor.rag.hybrid import HybridRetriever

    s = get_settings()
    retriever = HybridRetriever(s.index_dir, build_encoder(s))
    count = retriever.rebuild(s.docs_dir, s.chunk_size, s.chunk_overlap)
    print(f"Indexed {count} chunks from {s.docs_dir}")
    return 0


def _ask(args: argparse.Namespace) -> int:
    from stem_tutor.api.app import build_tutor

    tutor = build_tutor(get_settings())
    result = tutor.ask(" ".join(args.question), Subject(args.subject), Mode(args.mode))
    print(result.answer)
    if result.citations:
        print("\nSources:")
        for c in result.citations:
            page = f" p.{c.page}" if c.page else ""
            print(f"  - {c.source}{page}")
    print(f"\n[{result.route} · {result.latency_ms:.0f} ms]", file=sys.stderr)
    return 0


def _tools(_: argparse.Namespace) -> int:
    from stem_tutor.tools.base import default_registry

    for tool in default_registry():
        subjects = ", ".join(sorted(s.value for s in tool.subjects))
        print(f"{tool.name:<14} [{subjects}] {tool.description}")
    return 0


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="stem-tutor", description=__doc__)
    parser.add_argument("--version", action="version", version=f"%(prog)s {__version__}")
    sub = parser.add_subparsers(dest="command", required=True)

    p = sub.add_parser("serve", help="Run the HTTP API")
    p.add_argument("--host")
    p.add_argument("--port", type=int)
    p.add_argument("--reload", action="store_true", help="Restart on code changes (dev)")
    p.set_defaults(func=_serve)

    p = sub.add_parser("ingest", help="Index the documents in the docs folder")
    p.set_defaults(func=_ingest)

    p = sub.add_parser("ask", help="Ask a single question from the terminal")
    p.add_argument("question", nargs="+")
    p.add_argument("-s", "--subject", choices=[s.value for s in Subject], default="cs")
    p.add_argument("-m", "--mode", choices=[m.value for m in Mode], default="explain")
    p.set_defaults(func=_ask)

    p = sub.add_parser("tools", help="List the available tools, including plugins")
    p.set_defaults(func=_tools)
    return parser


def main(argv: Sequence[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    configure_logging(get_settings().log_level)
    code: int = args.func(args)
    return code


if __name__ == "__main__":  # pragma: no cover
    raise SystemExit(main())
