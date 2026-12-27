import asyncio
import hashlib
import ipaddress
import json
import os
import re
import uuid
from dataclasses import dataclass, field
from typing import Any
from urllib.parse import urlparse

from fastapi import Request
from mcp import ClientSession, StdioServerParameters
from mcp.client.auth import OAuthClientProvider, OAuthFlowError
from mcp.client.stdio import stdio_client
from mcp.client.streamable_http import (
    create_mcp_http_client,
    streamable_http_client,
)
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from solace.db.models import McpServer
from solace.db.session import get_session_factory
from solace.schemas.mcp import McpConnectionStatus, McpToolInfo
from solace.services.mcp_oauth import (
    PendingOAuthFlow,
    build_readonly_oauth_provider,
)

MAX_QUALIFIED_TOOL_NAME_LENGTH = 64
_SAFE_IDENT_RE = re.compile(r"[^a-zA-Z0-9_-]+")
_BLOCKED_HOSTNAMES = {"localhost", "localhost.localdomain"}


class McpConnectionError(Exception):
    """Raised when connecting to or calling a tool on an MCP server fails."""


def _unwrap_exception_message(exc: BaseException) -> str:
    """Extract readable leaf error messages from ``anyio`` ``ExceptionGroup`` wrappers."""
    if isinstance(exc, BaseExceptionGroup):
        messages: list[str] = []
        for sub in exc.exceptions:
            msg = _unwrap_exception_message(sub)
            if msg and msg not in messages:
                messages.append(msg)
        if messages:
            return "; ".join(messages)
    if isinstance(exc, OAuthFlowError) and "No redirect handler" in str(exc):
        return "OAuth sign-in required. Click 'Sign in' to authorize this server."
    return str(exc) or exc.__class__.__name__


def _strip_authorization_header(headers: dict[str, str] | None) -> dict[str, str] | None:
    """Drop manual Authorization headers so OAuthClientProvider owns bearer tokens."""
    if not headers:
        return None
    cleaned = {k: v for k, v in headers.items() if k.lower() != "authorization"}
    return cleaned or None


def validate_http_mcp_url(url: str, *, is_hosted: bool = False) -> None:
    """Validate an HTTP MCP server URL and enforce SSRF guardrails when hosted.

    Args:
        url: Candidate MCP server endpoint URL.
        is_hosted: When ``True`` (``RUNTIME_MODE=hosted``), require ``https://``
            and reject loopback, private, link-local, or reserved IP literals
            and ``localhost`` hostnames.

    Raises:
        ValueError: If the URL is malformed or violates the active security policy.
    """
    parsed = urlparse(url.strip())
    if parsed.scheme not in ("http", "https") or not parsed.hostname:
        raise ValueError("MCP HTTP URL must be a valid http:// or https:// URL")

    if not is_hosted:
        return

    if parsed.scheme != "https":
        raise ValueError("MCP HTTP URL must use https:// when RUNTIME_MODE=hosted")

    hostname = parsed.hostname.lower().rstrip(".")
    if hostname in _BLOCKED_HOSTNAMES or hostname.endswith((".localhost", ".local")):
        raise ValueError("Private or localhost MCP URLs are blocked in hosted mode")

    try:
        ip = ipaddress.ip_address(hostname)
    except ValueError:
        # Domain name (not an IP literal); DNS-level egress filtering belongs at proxy layer.
        return

    if (
        ip.is_private
        or ip.is_loopback
        or ip.is_link_local
        or ip.is_multicast
        or ip.is_reserved
        or ip.is_unspecified
    ):
        raise ValueError("Private or loopback IP MCP URLs are blocked in hosted mode")


@dataclass(frozen=True, slots=True)
class McpToolExecutionResult:
    """Normalized text result returned by an MCP tool invocation."""

    text: str
    is_error: bool


@dataclass
class _ServerRuntime:
    """Live background task owning one MCP session (stdio or HTTP) and its cancel scope."""

    mcp_server_id: uuid.UUID
    server_name: str
    slug: str
    transport: str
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
            parts.append(
                json.dumps(
                    item.model_dump() if hasattr(item, "model_dump") else str(item)
                )
            )

    if not parts:
        structured = getattr(result, "structured_content", None)
        if structured is not None:
            parts.append(json.dumps(structured, ensure_ascii=False))

    is_error = bool(getattr(result, "is_error", False))
    return McpToolExecutionResult(text="\n".join(parts), is_error=is_error)


class McpManager:
    """Manages active ``stdio`` and ``streamable_http`` MCP client sessions.

    Each connected server runs inside its own dedicated asyncio task so that
    ``anyio`` cancel scopes created by the MCP transports are entered and exited
    within the exact same task.
    """

    def __init__(
        self,
        default_timeout_seconds: int = 30,
        oauth_callback_url: str = "http://127.0.0.1:8000/api/mcp/oauth/callback",
    ) -> None:
        """Initialize an empty MCP session manager."""
        self._default_timeout_seconds = default_timeout_seconds
        self._oauth_callback_url = oauth_callback_url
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

    async def _run_connected_session(
        self,
        runtime: _ServerRuntime,
        session: ClientSession,
        *,
        oauth_flow: PendingOAuthFlow | None = None,
    ) -> None:
        """Initialize an open MCP session, discover tools, and wait until stopped."""
        if oauth_flow is None:
            await asyncio.wait_for(
                session.initialize(),
                timeout=self._default_timeout_seconds,
            )
        else:
            # Interactive OAuth waits for user browser consent inside initialize();
            # PendingOAuthFlow enforces the overall flow TTL.
            await session.initialize()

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
        if oauth_flow is not None:
            oauth_flow.mark_connected()

        # Keep the session alive until disconnect/shutdown signals stop_event.
        await runtime.stop_event.wait()

    async def _run_server_session(
        self,
        runtime: _ServerRuntime,
        *,
        stdio_params: StdioServerParameters | None = None,
        http_url: str | None = None,
        http_headers: dict[str, str] | None = None,
        oauth_provider: OAuthClientProvider | None = None,
        oauth_flow: PendingOAuthFlow | None = None,
    ) -> None:
        """Own one MCP transport + ``ClientSession`` lifecycle inside a single task."""
        try:
            if runtime.transport == "stdio":
                if stdio_params is None:
                    raise ValueError("Missing stdio parameters")
                # Open devnull with a real FD so captured stderr under pytest/workers works reliably.
                with open(os.devnull, "w", encoding="utf-8") as devnull:
                    async with stdio_client(stdio_params, errlog=devnull) as (
                        read_stream,
                        write_stream,
                    ):
                        async with ClientSession(read_stream, write_stream) as session:
                            await self._run_connected_session(runtime, session)
            elif runtime.transport == "streamable_http":
                if not http_url:
                    raise ValueError("Missing HTTP MCP URL")
                headers = (
                    _strip_authorization_header(http_headers)
                    if oauth_provider is not None
                    else (http_headers or None)
                )
                async with create_mcp_http_client(
                    headers=headers,
                    auth=oauth_provider,
                ) as http_client:
                    async with streamable_http_client(
                        http_url,
                        http_client=http_client,
                        terminate_on_close=True,
                    ) as (read_stream, write_stream):
                        async with ClientSession(read_stream, write_stream) as session:
                            await self._run_connected_session(
                                runtime,
                                session,
                                oauth_flow=oauth_flow,
                            )
            else:
                raise ValueError(f"Unsupported MCP transport: {runtime.transport}")
        except asyncio.CancelledError:
            if oauth_flow is not None:
                oauth_flow.cancel()
            raise
        except Exception as exc:
            error_msg = _unwrap_exception_message(exc)
            runtime.status = "error"
            runtime.error_detail = error_msg
            runtime.tools = []
            self._rebuild_tool_index()
            runtime.ready_event.set()
            if oauth_flow is not None:
                oauth_flow.mark_failed(error_msg)
        finally:
            runtime.session = None
            runtime.tools = []
            if runtime.status == "connected":
                runtime.status = "disconnected"
            self._rebuild_tool_index()

    def _spawn_session(
        self,
        server: McpServer,
        *,
        task_name: str,
        stdio_params: StdioServerParameters | None = None,
        http_url: str | None = None,
        http_headers: dict[str, str] | None = None,
        oauth_provider: OAuthClientProvider | None = None,
        oauth_flow: PendingOAuthFlow | None = None,
    ) -> _ServerRuntime:
        runtime = _ServerRuntime(
            mcp_server_id=server.id,
            server_name=server.name,
            slug=server.slug,
            transport=server.transport,
        )
        self._runtimes[server.id] = runtime
        runtime.task = asyncio.create_task(
            self._run_server_session(
                runtime,
                stdio_params=stdio_params,
                http_url=http_url,
                http_headers=http_headers,
                oauth_provider=oauth_provider,
                oauth_flow=oauth_flow,
            ),
            name=task_name,
        )
        return runtime

    async def connect_server(
        self,
        server: McpServer,
        *,
        session_factory: async_sessionmaker[AsyncSession] | None = None,
    ) -> list[McpToolInfo]:
        """Connect to a configured ``stdio`` or ``streamable_http`` MCP server.

        Replaces any existing active session for the same server ID. For OAuth
        servers, uses stored tokens (and automatic refresh) without opening a
        browser prompt; raises ``McpConnectionError`` if sign-in is required.
        """
        await self.disconnect_server(server.id)

        stdio_params: StdioServerParameters | None = None
        http_url: str | None = None
        http_headers: dict[str, str] | None = None
        oauth_provider: OAuthClientProvider | None = None

        if server.transport == "stdio":
            if not server.command:
                raise McpConnectionError(
                    f"MCP server '{server.name}' is missing a command"
                )
            merged_env = dict(os.environ)
            merged_env.update(server.env or {})
            stdio_params = StdioServerParameters(
                command=server.command,
                args=list(server.args or []),
                env=merged_env,
            )
        elif server.transport == "streamable_http":
            if not server.url:
                raise McpConnectionError(f"MCP server '{server.name}' is missing a URL")
            try:
                validate_http_mcp_url(server.url, is_hosted=False)
            except ValueError as exc:
                raise McpConnectionError(str(exc)) from exc
            http_url = server.url
            http_headers = dict(server.headers or {})
            if server.auth_type == "oauth":
                oauth_provider = build_readonly_oauth_provider(
                    server=server,
                    session_factory=session_factory or get_session_factory(),
                    callback_url=self._oauth_callback_url,
                )
        else:
            raise McpConnectionError(f"Unsupported MCP transport: {server.transport}")

        runtime = self._spawn_session(
            server,
            task_name=f"mcp-server-{server.slug}",
            stdio_params=stdio_params,
            http_url=http_url,
            http_headers=http_headers,
            oauth_provider=oauth_provider,
        )

        await runtime.ready_event.wait()
        if runtime.status != "connected":
            raise McpConnectionError(
                runtime.error_detail or f"Failed to connect to MCP server '{server.name}'"
            )
        return list(runtime.tools)

    async def start_oauth_connect(
        self,
        server: McpServer,
        *,
        oauth_flow: PendingOAuthFlow,
        session_factory: async_sessionmaker[AsyncSession] | None = None,
    ) -> str:
        """Start a background MCP session for an interactive OAuth sign-in flow.

        Returns the provider consent URL as soon as discovery and DCR finish.
        The background task stays paused inside ``OAuthClientProvider`` until
        ``oauth_flow.deliver_callback()`` supplies the authorization ``code``.
        """
        if server.transport != "streamable_http" or server.auth_type != "oauth":
            raise McpConnectionError(
                f"MCP server '{server.name}' is not configured for OAuth"
            )
        if not server.url:
            raise McpConnectionError(f"MCP server '{server.name}' is missing a URL")

        await self.disconnect_server(server.id)
        oauth_provider = oauth_flow.build_provider(
            server=server,
            session_factory=session_factory or get_session_factory(),
            callback_url=self._oauth_callback_url,
        )

        self._spawn_session(
            server,
            task_name=f"mcp-oauth-{server.slug}",
            http_url=server.url,
            http_headers=dict(server.headers or {}),
            oauth_provider=oauth_provider,
            oauth_flow=oauth_flow,
        )

        try:
            return await oauth_flow.wait_for_redirect(
                timeout=self._default_timeout_seconds
            )
        except TimeoutError as exc:
            oauth_flow.cancel("Timed out starting OAuth sign-in.")
            await self.disconnect_server(server.id)
            raise McpConnectionError(
                f"Timed out starting OAuth sign-in for '{server.name}'"
            ) from exc
        except Exception as exc:
            oauth_flow.cancel(str(exc))
            await self.disconnect_server(server.id)
            raise McpConnectionError(str(exc)) from exc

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
            raise McpConnectionError(
                f"Tool '{tool_name}' failed: {_unwrap_exception_message(exc)}"
            ) from exc

        return _format_tool_result(result)

    async def close_all(self) -> None:
        """Gracefully close all active MCP server sessions on app shutdown."""
        server_ids = list(self._runtimes.keys())
        for mcp_server_id in server_ids:
            await self.disconnect_server(mcp_server_id)


def get_mcp_manager(request: Request) -> McpManager:
    """Return the application-scoped ``McpManager`` stored on app state."""
    return request.app.state.mcp_manager
