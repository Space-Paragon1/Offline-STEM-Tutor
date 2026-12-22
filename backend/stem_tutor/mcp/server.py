"""The tutor's tools over the Model Context Protocol (MCP), on stdio.

MCP clients (Claude Desktop, IDEs, other agents) start ``stem-tutor mcp`` and
exchange JSON-RPC 2.0 messages with it, one per line on stdin and stdout. This
is a small, dependency-free implementation of the server side of the
``tools`` capability: ``initialize``, ``ping``, ``tools/list`` and
``tools/call``. Logs go to stderr, because stdout carries only protocol
messages.

Every exact tool is exposed with its JSON Schema, plus ``search_library``
(retrieval over the student's own documents) and, when enabled,
``run_python`` (the sandboxed code runner).
"""

from __future__ import annotations

import contextlib
import json
import logging
import re
import sys
from collections.abc import Callable, Mapping
from dataclasses import dataclass, field, replace
from typing import IO, Any

from pydantic import BaseModel, Field, ValidationError

from stem_tutor import __version__
from stem_tutor.config import Settings
from stem_tutor.tools.base import (
    ToolError,
    ToolRegistry,
    ToolResult,
    default_registry,
    input_schema,
)

log = logging.getLogger(__name__)

# Newest first. A client asking for one of these gets it; otherwise the newest.
PROTOCOL_VERSIONS = ("2025-06-18", "2025-03-26", "2024-11-05")

PARSE_ERROR = -32700
INVALID_REQUEST = -32600
METHOD_NOT_FOUND = -32601
INVALID_PARAMS = -32602
INTERNAL_ERROR = -32603

INSTRUCTIONS = (
    "Exact, offline STEM tools from Offline STEM Tutor. Prefer them to mental arithmetic: "
    "molar mass, molarity, equation balancing, ideal gas law, pH, algorithm complexity. "
    "Answers are Markdown with the working shown, plus structured values. "
    "search_library searches the student's own notes and textbooks; run_python runs short "
    "Python programs in a restricted sandbox and explains errors."
)

Handler = Callable[[Mapping[str, Any]], ToolResult]


@dataclass(frozen=True)
class MCPTool:
    name: str
    description: str
    input_schema: dict[str, Any]
    handler: Handler
    annotations: dict[str, Any] = field(default_factory=dict)

    def describe(self) -> dict[str, Any]:
        title = self.name.replace("_", " ").capitalize()
        return {
            "name": self.name,
            "title": title,
            "description": self.description,
            "inputSchema": self.input_schema,
            "annotations": {"title": title, **self.annotations},
        }


class RPCError(Exception):
    def __init__(self, code: int, message: str) -> None:
        super().__init__(message)
        self.code = code


class MCPServer:
    def __init__(self, tools: list[MCPTool], instructions: str = INSTRUCTIONS) -> None:
        self.tools = {t.name: t for t in tools}
        self.instructions = instructions
        self.protocol_version: str | None = None

    # -- message handling ----------------------------------------------------
    def handle(self, message: object) -> dict[str, Any] | list[dict[str, Any]] | None:
        """Handle one decoded message (or batch). Returns the response, or None."""
        if isinstance(message, list):  # JSON-RPC batch (allowed before 2025-06-18)
            if not message:
                return _error(None, INVALID_REQUEST, "Empty batch.")
            replies = [r for m in message if (r := self._handle_one(m)) is not None]
            return replies or None
        return self._handle_one(message)

    def _handle_one(self, message: object) -> dict[str, Any] | None:
        if not isinstance(message, dict) or message.get("jsonrpc") != "2.0":
            return _error(None, INVALID_REQUEST, "Expected a JSON-RPC 2.0 object.")
        msg_id = message.get("id")
        method = message.get("method")
        if not isinstance(method, str):
            if "result" in message or "error" in message:
                return None  # a response to a request we never send; ignore it
            return _error(msg_id, INVALID_REQUEST, "Missing method.")
        is_notification = "id" not in message
        params = message.get("params") or {}
        try:
            if not isinstance(params, dict):
                raise RPCError(INVALID_PARAMS, "params must be an object.")
            result = self._dispatch(method, params)
        except RPCError as e:
            return None if is_notification else _error(msg_id, e.code, str(e))
        except Exception:
            log.exception("MCP method %s failed", method)
            return None if is_notification else _error(msg_id, INTERNAL_ERROR, "Internal error.")
        if is_notification:
            return None
        return {"jsonrpc": "2.0", "id": msg_id, "result": result}

    def _dispatch(self, method: str, params: dict[str, Any]) -> dict[str, Any]:
        if method == "initialize":
            return self._initialize(params)
        if method == "ping":
            return {}
        if method == "tools/list":
            return {"tools": [t.describe() for t in self.tools.values()]}
        if method == "tools/call":
            return self._call(params)
        if method.startswith("notifications/"):
            return {}
        raise RPCError(METHOD_NOT_FOUND, f"Unknown method {method!r}.")

    def _initialize(self, params: dict[str, Any]) -> dict[str, Any]:
        requested = params.get("protocolVersion")
        version = requested if requested in PROTOCOL_VERSIONS else PROTOCOL_VERSIONS[0]
        self.protocol_version = version
        client = (params.get("clientInfo") or {}).get("name", "unknown client")
        log.info("MCP session with %s (protocol %s)", client, version)
        return {
            "protocolVersion": version,
            "capabilities": {"tools": {"listChanged": False}},
            "serverInfo": {
                "name": "stem-tutor",
                "title": "Offline STEM Tutor",
                "version": __version__,
            },
            "instructions": self.instructions,
        }

    def _call(self, params: dict[str, Any]) -> dict[str, Any]:
        name = params.get("name")
        tool = self.tools.get(name) if isinstance(name, str) else None
        if tool is None:
            raise RPCError(INVALID_PARAMS, f"Unknown tool {name!r}.")
        arguments = params.get("arguments") or {}
        if not isinstance(arguments, dict):
            raise RPCError(INVALID_PARAMS, "arguments must be an object.")
        try:
            result = tool.handler(arguments)
        except ToolError as e:
            # Reported as a tool result, not a protocol error, so the model can fix its call.
            return {"content": [{"type": "text", "text": str(e)}], "isError": True}
        reply: dict[str, Any] = {
            "content": [{"type": "text", "text": result.answer}],
            "isError": False,
        }
        if result.data:
            reply["structuredContent"] = dict(result.data)
        return reply

    # -- transport -----------------------------------------------------------
    def serve(self, reader: IO[str], writer: IO[str]) -> None:
        """Read newline-delimited JSON-RPC from ``reader`` until EOF."""
        for line in reader:
            if not line.strip():
                continue
            try:
                message = json.loads(line)
            except json.JSONDecodeError:
                reply: object = _error(None, PARSE_ERROR, "Invalid JSON.")
            else:
                reply = self.handle(message)
            if reply is not None:
                writer.write(json.dumps(reply, ensure_ascii=False, separators=(",", ":")) + "\n")
                writer.flush()


def _error(msg_id: object, code: int, message: str) -> dict[str, Any]:
    return {"jsonrpc": "2.0", "id": msg_id, "error": {"code": code, "message": message}}


# ---------------------------------------------------------------------------
# Tools
# ---------------------------------------------------------------------------

_API_IMAGE_RE = re.compile(r"!\[[^\]]*\]\(/v1/[^)]*\)\n*")
READ_ONLY = {"readOnlyHint": True, "idempotentHint": True, "openWorldHint": False}


def _validated(model: type[BaseModel], arguments: Mapping[str, Any]) -> Any:
    try:
        return model.model_validate(dict(arguments))
    except ValidationError as e:
        details = "; ".join(
            f"{'.'.join(map(str, err['loc'])) or 'arguments'}: {err['msg']}" for err in e.errors()
        )
        raise ToolError(f"Invalid arguments: {details}") from None


def registry_tools(registry: ToolRegistry) -> list[MCPTool]:
    def handler_for(name: str) -> Handler:
        def handle(arguments: Mapping[str, Any]) -> ToolResult:
            result = registry.call(name, arguments)
            # Drawings are served by the HTTP API, which an MCP client can't reach.
            return replace(result, answer=_API_IMAGE_RE.sub("", result.answer))

        return handle

    return [
        MCPTool(t.name, t.description, input_schema(t), handler_for(t.name), dict(READ_ONLY))
        for t in registry
    ]


class SearchArgs(BaseModel):
    query: str = Field(min_length=1, max_length=500, description="What to look for.")
    top_k: int = Field(3, ge=1, le=10, description="How many passages to return.")


def search_tool(settings: Settings) -> MCPTool:
    from stem_tutor.api.app import build_encoder
    from stem_tutor.rag.hybrid import HybridRetriever

    retriever: HybridRetriever | None = None

    def search(arguments: Mapping[str, Any]) -> ToolResult:
        nonlocal retriever
        args = _validated(SearchArgs, arguments)
        if retriever is None:  # loaded on first use: embeddings can take a few seconds
            retriever = HybridRetriever(settings.index_dir, build_encoder(settings))
            retriever.load()
        hits = retriever.retrieve(args.query, args.top_k, max(args.top_k, 8))
        if not hits:
            return ToolResult(
                "Nothing in the library matches. Add PDFs, Markdown or text files to the "
                f"tutor's library ({settings.docs_dir}) and re-index.",
                data={"results": []},
            )
        parts = []
        for i, h in enumerate(hits, start=1):
            page = f", p. {h.chunk.page}" if h.chunk.page else ""
            quote = " ".join(h.chunk.text.split())[:700]
            parts.append(f"{i}. **{h.chunk.source}{page}**\n\n   {quote}")
        return ToolResult(
            "\n\n".join(parts),
            data={
                "results": [
                    {
                        "source": h.chunk.source,
                        "page": h.chunk.page,
                        "text": h.chunk.text,
                        "score": round(h.score, 5),
                    }
                    for h in hits
                ]
            },
        )

    return MCPTool(
        "search_library",
        "Searches the student's own documents (PDFs, notes) with hybrid BM25 + embedding "
        "retrieval and returns the best passages with their source and page.",
        _schema(SearchArgs),
        search,
        dict(READ_ONLY),
    )


class RunArgs(BaseModel):
    code: str = Field(min_length=1, max_length=20_000, description="A Python 3 program.")
    stdin: str = Field("", max_length=10_000, description="Input for input(), one per line.")


def run_tool(settings: Settings) -> MCPTool:
    from stem_tutor.runner import explain, run_python

    def run(arguments: Mapping[str, Any]) -> ToolResult:
        args = _validated(RunArgs, arguments)
        limits = settings.run_limits
        result = run_python(args.code, args.stdin, limits)
        hint = explain(result, args.code, limits)
        status = f"{result.status} (exit code {result.exit_code}, {result.duration_ms:.0f} ms)"
        lines = [f"Status: {status}"]
        if result.stdout:
            lines.append(f"stdout:\n```\n{result.stdout.rstrip()}\n```")
        if result.stderr:
            lines.append(f"stderr:\n```\n{result.stderr.rstrip()}\n```")
        if hint:
            lines.append(f"Hint: {hint}")
        err = result.error
        return ToolResult(
            "\n\n".join(lines),
            data={
                "status": result.status,
                "exit_code": result.exit_code,
                "stdout": result.stdout,
                "stderr": result.stderr,
                "duration_ms": result.duration_ms,
                "truncated": result.truncated,
                "error": {"type": err.type, "message": err.message, "line": err.line}
                if err
                else None,
                "explanation": hint,
            },
        )

    return MCPTool(
        "run_python",
        "Runs a short Python 3 program in a restricted sandbox (no network, no other programs, "
        "files only in its own temporary folder, time and output limits) and returns its "
        "output, plus a plain-language hint when it fails.",
        _schema(RunArgs),
        run,
        {"readOnlyHint": False, "destructiveHint": False, "openWorldHint": False},
    )


def _schema(model: type[BaseModel]) -> dict[str, Any]:
    schema = model.model_json_schema()
    schema.pop("title", None)
    return schema


def build_server(settings: Settings, registry: ToolRegistry | None = None) -> MCPServer:
    tools = registry_tools(registry if registry is not None else default_registry())
    tools.append(search_tool(settings))
    if settings.enable_code_runner:
        tools.append(run_tool(settings))
    return MCPServer(tools)


def main(settings: Settings) -> int:
    server = build_server(settings)
    log.info("MCP server ready with %d tools", len(server.tools))
    # Line-buffered UTF-8 regardless of the platform's default encoding.
    with (
        open(sys.stdin.fileno(), encoding="utf-8", closefd=False) as stdin,
        open(sys.stdout.fileno(), "w", encoding="utf-8", closefd=False) as stdout,
        contextlib.suppress(KeyboardInterrupt),
    ):
        server.serve(stdin, stdout)
    return 0
