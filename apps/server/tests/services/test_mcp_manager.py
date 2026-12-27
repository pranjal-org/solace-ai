import json
import sys
import threading
import uuid
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path

import pytest

from solace.db.models import McpServer
from solace.services.mcp_manager import (
    MAX_QUALIFIED_TOOL_NAME_LENGTH,
    McpConnectionError,
    McpManager,
    _unwrap_exception_message,
    qualify_tool_name,
    validate_http_mcp_url,
)

FIXTURE_SERVER = Path(__file__).resolve().parents[1] / "fixtures" / "echo_mcp_server.py"


def test_qualify_tool_name_sanitizes_and_clamps() -> None:
    short = qualify_tool_name("local_notes", "read_file")
    assert short == "mcp__local_notes__read_file"

    long_a = qualify_tool_name("very_long_server_slug_alpha", "a" * 60 + "_one")
    long_b = qualify_tool_name("very_long_server_slug_alpha", "a" * 60 + "_two")
    assert len(long_a) <= MAX_QUALIFIED_TOOL_NAME_LENGTH
    assert len(long_b) <= MAX_QUALIFIED_TOOL_NAME_LENGTH
    assert long_a != long_b


def test_unwrap_exception_message_extracts_taskgroup_leaf() -> None:
    nested = ExceptionGroup(
        "unhandled errors in a TaskGroup",
        [
            ExceptionGroup(
                "inner",
                [RuntimeError("401 Unauthorized from remote MCP")],
            )
        ],
    )
    assert _unwrap_exception_message(nested) == "401 Unauthorized from remote MCP"


def test_validate_http_mcp_url_ssrf_policy() -> None:
    # Local mode permits http:// loopback.
    validate_http_mcp_url("http://127.0.0.1:9000/mcp", is_hosted=False)
    validate_http_mcp_url("https://api.example.com/mcp", is_hosted=True)

    for bad_url in (
        "ftp://example.com/mcp",
        "not-a-url",
        "http://example.com/mcp",
        "https://localhost/mcp",
        "https://127.0.0.1/mcp",
        "https://169.254.169.254/latest/meta-data",
        "https://10.0.0.5/mcp",
    ):
        with pytest.raises(ValueError):
            validate_http_mcp_url(bad_url, is_hosted=True)


async def test_mcp_manager_connect_call_env_and_disconnect() -> None:
    manager = McpManager(default_timeout_seconds=10)
    server = McpServer(
        id=uuid.uuid4(),
        name="Echo Server",
        slug="echo_server",
        transport="stdio",
        command=sys.executable,
        args=[str(FIXTURE_SERVER)],
        env={"ECHO_PREFIX": "prefix:"},
        enabled=True,
    )

    try:
        tools = await manager.connect_server(server)
        status, count, err = manager.get_status(server.id)
        assert status == "connected"
        assert count == 2
        assert err is None
        assert {t.name for t in tools} == {"echo", "slow_tool"}

        qualified_echo = qualify_tool_name(server.slug, "echo")
        assert manager.resolve_qualified_tool(qualified_echo) == (server.id, "echo")

        result = await manager.call_tool(qualified_echo, {"text": "hello"})
        assert result.is_error is False
        assert result.text == "prefix:hello"

        # Verify timeout handling on slow_tool.
        qualified_slow = qualify_tool_name(server.slug, "slow_tool")
        with pytest.raises(McpConnectionError, match="timed out"):
            await manager.call_tool(qualified_slow, {"seconds": 3}, timeout_seconds=1)
    finally:
        await manager.close_all()

    status, count, _ = manager.get_status(server.id)
    assert status == "disconnected"
    assert count == 0


async def test_mcp_manager_streamable_http_connect_auth_and_call() -> None:
    seen_auth_headers: list[str | None] = []

    class _StreamableHttpHandler(BaseHTTPRequestHandler):
        def log_message(self, format: str, *args: object) -> None:
            return

        def do_DELETE(self) -> None:
            self.send_response(200)
            self.end_headers()

        def do_POST(self) -> None:
            seen_auth_headers.append(self.headers.get("Authorization"))
            length = int(self.headers.get("Content-Length", "0"))
            body = json.loads(self.rfile.read(length).decode("utf-8"))
            method = body.get("method")
            req_id = body.get("id")

            # Notifications expect 202 Accepted with empty body.
            if req_id is None:
                self.send_response(202)
                self.end_headers()
                return

            if method == "initialize":
                payload = {
                    "jsonrpc": "2.0",
                    "id": req_id,
                    "result": {
                        "protocolVersion": body.get("params", {}).get(
                            "protocolVersion", "2025-03-26"
                        ),
                        "capabilities": {"tools": {}},
                        "serverInfo": {"name": "http-echo", "version": "1.0.0"},
                    },
                }
            elif method == "tools/list":
                payload = {
                    "jsonrpc": "2.0",
                    "id": req_id,
                    "result": {
                        "tools": [
                            {
                                "name": "ping_http",
                                "description": "Echo over Streamable HTTP",
                                "inputSchema": {
                                    "type": "object",
                                    "properties": {"text": {"type": "string"}},
                                },
                            }
                        ]
                    },
                }
            elif method == "tools/call":
                text = body.get("params", {}).get("arguments", {}).get("text", "")
                payload = {
                    "jsonrpc": "2.0",
                    "id": req_id,
                    "result": {
                        "content": [{"type": "text", "text": f"http:{text}"}],
                        "isError": False,
                    },
                }
            else:
                payload = {
                    "jsonrpc": "2.0",
                    "id": req_id,
                    "error": {"code": -32601, "message": "Method not found"},
                }

            encoded = json.dumps(payload).encode("utf-8")
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.send_header("Mcp-Session-Id", "sess-123")
            self.send_header("Content-Length", str(len(encoded)))
            self.end_headers()
            self.wfile.write(encoded)

    http_server = HTTPServer(("127.0.0.1", 0), _StreamableHttpHandler)
    port = http_server.server_port
    thread = threading.Thread(target=http_server.serve_forever, daemon=True)
    thread.start()

    manager = McpManager(default_timeout_seconds=10)
    server = McpServer(
        id=uuid.uuid4(),
        name="HTTP Echo",
        slug="http_echo",
        transport="streamable_http",
        command=None,
        url=f"http://127.0.0.1:{port}/mcp",
        headers={"Authorization": "Bearer secret-token"},
        enabled=True,
    )

    try:
        tools = await manager.connect_server(server)
        assert [t.name for t in tools] == ["ping_http"]
        qualified = qualify_tool_name(server.slug, "ping_http")
        result = await manager.call_tool(qualified, {"text": "pong"})
        assert result.is_error is False
        assert result.text == "http:pong"
        assert all(h == "Bearer secret-token" for h in seen_auth_headers)
    finally:
        await manager.close_all()
        http_server.shutdown()
        http_server.server_close()
