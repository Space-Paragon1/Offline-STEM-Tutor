from __future__ import annotations

import io
import json
import os
import subprocess
import sys
from pathlib import Path
from typing import Any

import pytest

from stem_tutor.config import Settings
from stem_tutor.mcp.server import PROTOCOL_VERSIONS, MCPServer, build_server
from stem_tutor.rag.hybrid import HybridRetriever
from stem_tutor.tools.base import default_registry


def rpc(method: str, params: Any = None, msg_id: int = 1) -> dict[str, Any]:
    msg: dict[str, Any] = {"jsonrpc": "2.0", "id": msg_id, "method": method}
    if params is not None:
        msg["params"] = params
    return msg


@pytest.fixture
def server(settings: Settings, retriever: HybridRetriever) -> MCPServer:
    # `retriever` builds the index on disk, which search_library loads.
    return build_server(settings, default_registry(load_plugins=False))


def call(server: MCPServer, name: str, arguments: dict[str, Any]) -> dict[str, Any]:
    reply = server.handle(rpc("tools/call", {"name": name, "arguments": arguments}))
    assert isinstance(reply, dict)
    result: dict[str, Any] = reply["result"]
    return result


class TestProtocol:
    def test_initialize_negotiates_version(self, server: MCPServer) -> None:
        reply = server.handle(rpc("initialize", {"protocolVersion": "2025-03-26"}))
        assert isinstance(reply, dict)
        result = reply["result"]
        assert result["protocolVersion"] == "2025-03-26"
        assert result["capabilities"] == {"tools": {"listChanged": False}}
        assert result["serverInfo"]["name"] == "stem-tutor"
        assert "molar mass" in result["instructions"]

    def test_unknown_version_gets_latest(self, server: MCPServer) -> None:
        reply = server.handle(rpc("initialize", {"protocolVersion": "1999-01-01"}))
        assert isinstance(reply, dict)
        assert reply["result"]["protocolVersion"] == PROTOCOL_VERSIONS[0]

    def test_ping(self, server: MCPServer) -> None:
        assert server.handle(rpc("ping", msg_id=7)) == {"jsonrpc": "2.0", "id": 7, "result": {}}

    def test_notifications_get_no_reply(self, server: MCPServer) -> None:
        note = {"jsonrpc": "2.0", "method": "notifications/initialized"}
        assert server.handle(note) is None

    def test_unknown_method(self, server: MCPServer) -> None:
        reply = server.handle(rpc("resources/list"))
        assert isinstance(reply, dict)
        assert reply["error"]["code"] == -32601

    @pytest.mark.parametrize(
        "bad", [[], {"id": 1, "method": "ping"}, {"jsonrpc": "2.0", "id": 1}, "ping"]
    )
    def test_invalid_requests(self, server: MCPServer, bad: object) -> None:
        reply = server.handle(bad)
        assert isinstance(reply, dict)
        assert reply["error"]["code"] == -32600

    def test_client_responses_are_ignored(self, server: MCPServer) -> None:
        assert server.handle({"jsonrpc": "2.0", "id": 4, "result": {}}) is None

    def test_batch(self, server: MCPServer) -> None:
        replies = server.handle([rpc("ping", msg_id=1), rpc("ping", msg_id=2)])
        assert isinstance(replies, list)
        assert [r["id"] for r in replies] == [1, 2]

    def test_params_must_be_an_object(self, server: MCPServer) -> None:
        reply = server.handle({"jsonrpc": "2.0", "id": 1, "method": "ping", "params": [1]})
        assert isinstance(reply, dict)
        assert reply["error"]["code"] == -32602


class TestTools:
    def test_list(self, server: MCPServer) -> None:
        reply = server.handle(rpc("tools/list"))
        assert isinstance(reply, dict)
        tools = {t["name"]: t for t in reply["result"]["tools"]}
        assert {"molar_mass", "balance_equation", "ph", "search_library", "run_python"} <= set(
            tools
        )
        assert tools["molar_mass"]["inputSchema"]["required"] == ["formula"]
        assert tools["molar_mass"]["annotations"]["readOnlyHint"] is True
        assert tools["balance_equation"]["title"] == "Balance equation"

    def test_call_returns_text_and_structured_content(self, server: MCPServer) -> None:
        result = call(server, "balance_equation", {"equation": "Fe + O2 -> Fe2O3"})
        assert result["isError"] is False
        assert result["content"][0]["text"].startswith("**4 Fe + 3 O2 → 2 Fe2O3**")
        assert result["structuredContent"]["balanced"] == "4 Fe + 3 O2 → 2 Fe2O3"

    def test_bad_arguments_are_a_tool_error(self, server: MCPServer) -> None:
        result = call(server, "ideal_gas", {"pressure": 1})
        assert result["isError"] is True
        assert "exactly three" in result["content"][0]["text"]

    def test_unknown_tool_is_a_protocol_error(self, server: MCPServer) -> None:
        reply = server.handle(rpc("tools/call", {"name": "nope", "arguments": {}}))
        assert isinstance(reply, dict)
        assert reply["error"]["code"] == -32602

    def test_search_library(self, server: MCPServer) -> None:
        result = call(server, "search_library", {"query": "why is phenol acidic", "top_k": 1})
        assert result["isError"] is False
        assert result["structuredContent"]["results"][0]["source"] == "phenol.txt"
        assert "phenoxide" in result["content"][0]["text"]

    def test_search_validates(self, server: MCPServer) -> None:
        result = call(server, "search_library", {"query": ""})
        assert result["isError"] is True

    def test_run_python(self, server: MCPServer) -> None:
        result = call(server, "run_python", {"code": "print(sum(range(10)))"})
        assert result["structuredContent"]["stdout"] == "45\n"
        result = call(server, "run_python", {"code": "print(1/0)"})
        assert result["structuredContent"]["error"]["type"] == "ZeroDivisionError"
        assert "Hint:" in result["content"][0]["text"]

    def test_runner_can_be_left_out(self, settings: Settings) -> None:
        settings.enable_code_runner = False
        server = build_server(settings, default_registry(load_plugins=False))
        assert "run_python" not in server.tools


def test_serve_reads_and_writes_lines(server: MCPServer) -> None:
    ping, listing = rpc("ping", msg_id=1), rpc("tools/list", msg_id=2)
    lines = [json.dumps(ping), "", "not json", json.dumps(listing)]
    inp = io.StringIO("\n".join(lines) + "\n")
    out = io.StringIO()
    server.serve(inp, out)
    replies = [json.loads(line) for line in out.getvalue().splitlines()]
    assert [r.get("id") for r in replies] == [1, None, 2]
    assert replies[1]["error"]["code"] == -32700


def test_stdio_end_to_end(tmp_path: Path) -> None:
    """The real `stem-tutor mcp` process speaks only JSON-RPC on stdout."""
    messages = [
        rpc("initialize", {"protocolVersion": "2025-06-18", "clientInfo": {"name": "test"}}),
        {"jsonrpc": "2.0", "method": "notifications/initialized"},
        rpc("tools/call", {"name": "molar_mass", "arguments": {"formula": "H2O"}}, msg_id=2),
    ]
    env = {**os.environ, "STEM_TUTOR_DATA_DIR": str(tmp_path), "STEM_TUTOR_LLM_PROVIDER": "fake"}
    proc = subprocess.run(
        [sys.executable, "-m", "stem_tutor.cli", "mcp"],
        input="".join(json.dumps(m) + "\n" for m in messages),
        capture_output=True,
        text=True,
        env=env,
        timeout=60,
        check=True,
    )
    replies = [json.loads(line) for line in proc.stdout.splitlines()]
    assert [r["id"] for r in replies] == [1, 2]
    assert replies[1]["result"]["structuredContent"]["molar_mass"] == pytest.approx(18.015)
