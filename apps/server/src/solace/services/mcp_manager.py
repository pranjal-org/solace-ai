import asyncio
import hashlib
import json
import os
import re
import uuid
from contextlib import AsyncExitStack
from dataclasses import dataclass, field
from typing import Any

from fastapi import Request
from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client

from solace.db.models import McpServer
from solace.schemas.mcp import McpConnectionStatus, McpToolInfo

MAX_QUALIFIED_TOOL_NAME_LENGTH = 64
_SAFE_IDENT_RE = re.compile(r"[^a-zA-Z0-9_-]+")


class McpConnectionError(Exception):
    """Raised when connecting to or calling a tool on an MCP server fails."""


@dataclass(frozen=True, slots=True)
class McpToolExecutionResult:
    """Normalized text result returned by an MCP tool invocation."""

    text: str
    is_error: bool


@dataclass
class _ServerRuntime:
    """Live background task owning one MCP ``stdio`` session and its cancel scope."""

    mcp_server_id: uuid.UUID
    server_name: str
    slug: str
    status: McpConnectionStatus = "connecting"
    error_detail: str | None = None
    session: ClientSession | None = None
    tools: list[McpToolInfo] = field(default_factory=list)
    ready_event: asyncio.Event = field(default_factory=asyncio.Event)
    stop_event: asyncio.Event = field(default_factory=asyncio.Event)
    task: asyncio.Task[None] | None = None


def qualify_tool_name(slug: str, tool_name: str) -> str:
    """Build a Gemini-compatible unique function name for an MCP tool.

    Gemini requires function names matching ``[a-zA-Z0-9_-]`` and at most
    64 characters. When the qualified name exceeds 64 chars, append a short
    SHA-1 digest so distinct tools never collide.
    """
    safe_slug = _SAFE_IDENT_RE.sub("_", slug).strip("_") or "server"
    safe_tool = _SAFE_IDENT_RE.sub("_", tool_name).strip("_") or "tool"
    candidate = f"mcp__{safe_slug}__{safe_tool}"
    if len(candidate) <= MAX_QUALIFIED_TOOL_NAME_LENGTH:
        return candidate

    digest = hashlib.sha1(f"{slug}:{tool_name}".encode()).hexdigest()[:8]
    # Reserve: "mcp__" (5) + "__" (2) + "_" (1) + digest (8) = 16 chars
    slug_part = safe_slug[:18].rstrip("_") or "srv"
    tool_budget = MAX_QUALIFIED_TOOL_NAME_LENGTH - (5 + len(slug_part) + 2 + 1 + 8)
    tool_part = safe_tool[:tool_budget].rstrip("_") or "tool"
    return f"mcp__{slug_part}__{tool_part}_{digest}"


def _format_tool_result(result: Any) -> McpToolExecutionResult:
    """Extract readable text and error flag from an MCP ``CallToolResult``."""
    parts: list[str] = []
    for item in getattr(result, "content", None) or []:
        text = getattr(item, "text", None)
        if isinstance(text, str):
            parts.append(text)
        else:
            parts.append(json.dumps(item.model_dump() if hasattr(item, "model_dump") else str(item)))

    if not parts:
        structured = getattr(result, "structured_content", None)
        if structured is not None:
            parts.append(json.dumps(structured, ensure_ascii=False))

    is_error = bool(getattr(result, "is_error", False))
    return McpToolExecutionResult(text="\n".join(parts), is_error=is_error)


class McpManager:
    """Manages active local ``stdio`` MCP client sessions and tool discovery.

    Each connected server runs inside its own dedicated asyncio task so that
    ``anyio`` cancel scopes created by ``stdio_client`` are entered and exited
    within the exact same task.
    """

    def __init__(self, default_timeout_seconds: int = 30) -> None:
        """Initialize an empty MCP session manager."""
        self._default_timeout_seconds = default_timeout_seconds
        self._runtimes: dict[uuid.UUID, _ServerRuntime] = {}
        self._tool_index: dict[str, tuple[uuid.UUID, str]] = {}

    def get_status(
        self, mcp_server_id: uuid.UUID
    ) -> tuple[McpConnectionStatus, int, str | None]:
        """Return ``(status, tool_count, error_detail)`` for a server."""
        runtime = self._runtimes.get(mcp_server_id)
        if runtime is None:
            return ("disconnected", 0, None)
        return (runtime.status, len(runtime.tools), runtime.error_detail)

    def get_server_tools(self, mcp_server_id: uuid.UUID) -> list[McpToolInfo]:
        """Return cached tools discovered on a connected server."""
        runtime = self._runtimes.get(mcp_server_id)
        if runtime is None or runtime.status != "connected":
            return []
        return list(runtime.tools)

    def list_active_tools(self) -> list[McpToolInfo]:
        """Return all tools across all currently connected MCP servers."""
        tools: list[McpToolInfo] = []
        for runtime in self._runtimes.values():
            if runtime.status == "connected":
                tools.extend(runtime.tools)
        return tools

    def resolve_qualified_tool(self, qualified_name: str) -> tuple[uuid.UUID, str] | None:
        """Map a qualified Gemini tool name back to ``(mcp_server_id, tool_name)``."""
        return self._tool_index.get(qualified_name)

    def _rebuild_tool_index(self) -> None:
        index: dict[str, tuple[uuid.UUID, str]] = {}
        for runtime in self._runtimes.values():
            if runtime.status != "connected":
                continue
            for tool in runtime.tools:
                index[tool.qualified_name] = (runtime.mcp_server_id, tool.name)
        self._tool_index = index

    async def _run_server_session(
        self,
        runtime: _ServerRuntime,
        params: StdioServerParameters,
    ) -> None:
        """Own one ``stdio_client`` + ``ClientSession`` lifecycle inside a single task."""
        exit_stack = AsyncExitStack()
        devnull = None
        try:
            # Open devnull with a real FD so captured stderr under pytest/workers works reliably.
            devnull = open(os.devnull, "w", encoding="utf-8")
            read_stream, write_stream = await exit_stack.enter_async_context(
                stdio_client(params, errlog=devnull)
            )
            session = await exit_stack.enter_async_context(
                ClientSession(read_stream, write_stream)
            )
            await asyncio.wait_for(
                session.initialize(),
                timeout=self._default_timeout_seconds,
            )
            tools_result = await asyncio.wait_for(
                session.list_tools(),
                timeout=self._default_timeout_seconds,
            )

            discovered: list[McpToolInfo] = []
            for tool in tools_result.tools:
                raw_schema = getattr(tool, "input_schema", None)
                schema = dict(raw_schema) if isinstance(raw_schema, dict) else {}
                discovered.append(
                    McpToolInfo(
                        mcp_server_id=runtime.mcp_server_id,
                        server_name=runtime.server_name,
                        name=tool.name,
                        qualified_name=qualify_tool_name(runtime.slug, tool.name),
                        description=tool.description or "",
                        input_schema=schema,
                    )
                )

            runtime.session = session
            runtime.tools = discovered
            runtime.status = "connected"
            runtime.error_detail = None
            self._rebuild_tool_index()
            runtime.ready_event.set()

            # Keep the session alive until disconnect/shutdown signals stop_event.
            await runtime.stop_event.wait()
        except Exception as exc:
            runtime.status = "error"
            runtime.error_detail = str(exc) or exc.__class__.__name__
            runtime.tools = []
            self._rebuild_tool_index()
            runtime.ready_event.set()
        finally:
            runtime.session = None
            runtime.tools = []
            if runtime.status == "connected":
                runtime.status = "disconnected"
            self._rebuild_tool_index()
            try:
                await exit_stack.aclose()
            except Exception:
                # Avoid masking shutdown errors if the subprocess already exited.
                pass
            if devnull is not None:
                devnull.close()

    async def connect_server(self, server: McpServer) -> list[McpToolInfo]:
        """Connect to a configured ``stdio`` MCP server and discover its tools.

        Replaces any existing active session for the same server ID.

        Args:
            server: Persisted ``McpServer`` row to launch and handshake with.

        Returns:
            List of discovered ``McpToolInfo`` objects.

        Raises:
            McpConnectionError: If spawning, handshake, or tool discovery fails.
        """
        await self.disconnect_server(server.id)

        merged_env = dict(os.environ)
        merged_env.update(server.env or {})
        params = StdioServerParameters(
            command=server.command,
            args=list(server.args or []),
            env=merged_env,
        )

        runtime = _ServerRuntime(
            mcp_server_id=server.id,
            server_name=server.name,
            slug=server.slug,
        )
        self._runtimes[server.id] = runtime
        runtime.task = asyncio.create_task(
            self._run_server_session(runtime, params),
            name=f"mcp-server-{server.slug}",
        )

        await runtime.ready_event.wait()
        if runtime.status != "connected":
            raise McpConnectionError(
                runtime.error_detail or f"Failed to connect to MCP server '{server.name}'"
            )
        return list(runtime.tools)

    async def disconnect_server(self, mcp_server_id: uuid.UUID) -> None:
        """Gracefully terminate a running MCP server session without deleting config."""
        runtime = self._runtimes.pop(mcp_server_id, None)
        if runtime is None:
            return

        runtime.stop_event.set()
        if runtime.task is not None:
            try:
                await asyncio.wait_for(runtime.task, timeout=5.0)
            except TimeoutError:
                runtime.task.cancel()
                try:
                    await runtime.task
                except (asyncio.CancelledError, Exception):
                    pass
        self._rebuild_tool_index()

    async def call_tool(
        self,
        qualified_name: str,
        arguments: dict[str, Any],
        *,
        timeout_seconds: int | None = None,
    ) -> McpToolExecutionResult:
        """Execute a tool on its owning MCP server with timeout protection.

        Args:
            qualified_name: Namespaced function name previously returned by
                ``list_active_tools()``.
            arguments: JSON argument dictionary emitted by the LLM.
            timeout_seconds: Optional per-call timeout override.

        Returns:
            ``McpToolExecutionResult`` containing extracted text and error flag.

        Raises:
            McpConnectionError: If the tool/server is disconnected or times out.
        """
        target = self._tool_index.get(qualified_name)
        if target is None:
            raise McpConnectionError(f"Unknown or disconnected MCP tool: {qualified_name}")

        mcp_server_id, tool_name = target
        runtime = self._runtimes.get(mcp_server_id)
        if runtime is None or runtime.session is None or runtime.status != "connected":
            raise McpConnectionError(
                f"MCP server for tool '{tool_name}' is not connected"
            )

        timeout = float(timeout_seconds or self._default_timeout_seconds)
        try:
            result = await asyncio.wait_for(
                runtime.session.call_tool(
                    tool_name,
                    arguments=arguments,
                    read_timeout_seconds=timeout,
                ),
                timeout=timeout + 1.0,
            )
        except TimeoutError as exc:
            raise McpConnectionError(
                f"Tool '{tool_name}' timed out after {int(timeout)}s"
            ) from exc
        except Exception as exc:
            raise McpConnectionError(f"Tool '{tool_name}' failed: {exc}") from exc

        return _format_tool_result(result)

    async def close_all(self) -> None:
        """Gracefully close all active MCP server subprocesses on app shutdown."""
        server_ids = list(self._runtimes.keys())
        for mcp_server_id in server_ids:
            await self.disconnect_server(mcp_server_id)


def get_mcp_manager(request: Request) -> McpManager:
    """Return the application-scoped ``McpManager`` stored on app state."""
    return request.app.state.mcp_manager
