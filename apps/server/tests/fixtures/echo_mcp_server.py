"""Minimal stdlib JSON-RPC 2.0 stdio MCP server fixture for M7 tests."""

import json
import os
import sys
import time


TOOLS = [
    {
        "name": "echo",
        "description": "Echo back input text with an optional ECHO_PREFIX env var.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "text": {"type": "string", "description": "Text to echo back."},
            },
            "required": ["text"],
        },
    },
    {
        "name": "slow_tool",
        "description": "Sleep for the requested seconds (used for timeout tests).",
        "inputSchema": {
            "type": "object",
            "properties": {
                "seconds": {"type": "number"},
            },
            "required": ["seconds"],
        },
    },
]


def _send(payload: dict) -> None:
    sys.stdout.write(json.dumps(payload) + "\n")
    sys.stdout.flush()


def main() -> None:
    for line in sys.stdin:
        line = line.strip()
        if not line:
            continue
        req = json.loads(line)
        method = req.get("method")
        req_id = req.get("id")
        params = req.get("params") or {}

        # Notifications have no id and expect no reply.
        if req_id is None:
            continue

        if method == "initialize":
            _send(
                {
                    "jsonrpc": "2.0",
                    "id": req_id,
                    "result": {
                        "protocolVersion": params.get("protocolVersion", "2024-11-05"),
                        "capabilities": {"tools": {}},
                        "serverInfo": {"name": "echo-mcp", "version": "1.0.0"},
                    },
                }
            )
        elif method == "tools/list":
            _send(
                {
                    "jsonrpc": "2.0",
                    "id": req_id,
                    "result": {"tools": TOOLS},
                }
            )
        elif method == "tools/call":
            name = params.get("name")
            args = params.get("arguments") or {}
            if name == "echo":
                prefix = os.environ.get("ECHO_PREFIX", "")
                text = f"{prefix}{args.get('text', '')}"
                _send(
                    {
                        "jsonrpc": "2.0",
                        "id": req_id,
                        "result": {
                            "content": [{"type": "text", "text": text}],
                            "isError": False,
                        },
                    }
                )
            elif name == "slow_tool":
                time.sleep(float(args.get("seconds", 2)))
                _send(
                    {
                        "jsonrpc": "2.0",
                        "id": req_id,
                        "result": {
                            "content": [{"type": "text", "text": "done"}],
                            "isError": False,
                        },
                    }
                )
            else:
                _send(
                    {
                        "jsonrpc": "2.0",
                        "id": req_id,
                        "result": {
                            "content": [{"type": "text", "text": f"Unknown tool: {name}"}],
                            "isError": True,
                        },
                    }
                )
        else:
            _send(
                {
                    "jsonrpc": "2.0",
                    "id": req_id,
                    "error": {"code": -32601, "message": f"Method not found: {method}"},
                }
            )


if __name__ == "__main__":
    main()
