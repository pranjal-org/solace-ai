import sys
import uuid
from pathlib import Path

import pytest

from solace.db.models import McpServer
from solace.services.mcp_manager import (
    MAX_QUALIFIED_TOOL_NAME_LENGTH,
    McpConnectionError,
    McpManager,
    qualify_tool_name,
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
