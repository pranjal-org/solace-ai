import re
import uuid
from collections import defaultdict
from typing import Any

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from solace.db.base import utc_now
from solace.db.models import (
    MCP_SERVER_SLUG_MAX_LENGTH,
    McpServer,
    ToolApprovalRule,
    ToolCall,
    ToolCallStatus,
)
from solace.schemas.mcp import ToolApprovalRuleResponse, ToolCallResponse

_SLUG_RE = re.compile(r"[^a-z0-9]+")
UNSET: Any = object()


def slugify_server_name(name: str, max_length: int = MCP_SERVER_SLUG_MAX_LENGTH) -> str:
    """Convert a human-readable server name into a safe lowercase slug."""
    raw = _SLUG_RE.sub("_", name.strip().lower()).strip("_")
    slug = raw[:max_length].strip("_")
    return slug or "server"


async def _generate_unique_slug(
    session: AsyncSession,
    name: str,
    *,
    exclude_id: uuid.UUID | None = None,
) -> str:
    """Return a unique slug derived from ``name``, appending a numeric suffix if needed."""
    base = slugify_server_name(name)
    stmt = select(McpServer.slug)
    if exclude_id is not None:
        stmt = stmt.where(McpServer.id != exclude_id)
    existing = set((await session.execute(stmt)).scalars().all())

    if base not in existing:
        return base

    suffix = 2
    while True:
        tag = f"_{suffix}"
        trimmed = base[: MCP_SERVER_SLUG_MAX_LENGTH - len(tag)].rstrip("_")
        candidate = f"{trimmed or 'server'}{tag}"
        if candidate not in existing:
            return candidate
        suffix += 1


async def create_server(
    session: AsyncSession,
    *,
    name: str,
    transport: str,
    command: str | None = None,
    args: list[str] | None = None,
    env: dict[str, str] | None = None,
    url: str | None = None,
    headers: dict[str, str] | None = None,
    auth_type: str = "none",
    oauth_scope: str | None = None,
    oauth_client_id: str | None = None,
    oauth_client_secret: str | None = None,
    enabled: bool = True,
) -> McpServer:
    """Persist a new MCP server configuration.

    Args:
        session: Active async database session.
        name: Unique human-readable server label.
        transport: Transport protocol (``stdio`` or ``streamable_http``).
        command: Executable invoked for ``stdio`` servers.
        args: List of CLI arguments passed to ``command``.
        env: Environment variables supplied to ``stdio`` subprocesses.
        url: Endpoint URL for ``streamable_http`` servers.
        headers: HTTP headers supplied to ``streamable_http`` servers.
        auth_type: Authentication mode for HTTP servers (``none`` or ``oauth``).
        oauth_scope: Optional space-delimited OAuth scope override.
        oauth_client_id: Optional pre-registered OAuth client ID.
        oauth_client_secret: Optional pre-registered OAuth client secret.
        enabled: Whether the server is enabled for connection and tool use.

    Returns:
        Newly persisted ``McpServer`` ORM row.
    """
    slug = await _generate_unique_slug(session, name)
    now = utc_now()
    is_http = transport == "streamable_http"
    is_oauth = is_http and auth_type == "oauth"
    server = McpServer(
        name=name,
        slug=slug,
        transport=transport,
        command=command if transport == "stdio" else None,
        args=list(args or []) if transport == "stdio" else [],
        env=dict(env or {}) if transport == "stdio" else {},
        url=url if is_http else None,
        headers=dict(headers or {}) if is_http else {},
        auth_type="oauth" if is_oauth else "none",
        oauth_scope=oauth_scope if is_oauth else None,
        oauth_client_id=oauth_client_id if is_oauth else None,
        oauth_client_secret=oauth_client_secret if is_oauth else None,
        enabled=enabled,
        created_at=now,
        updated_at=now,
    )
    session.add(server)
    await session.commit()
    await session.refresh(server)
    return server


async def list_servers(session: AsyncSession) -> list[McpServer]:
    """Return all configured MCP servers ordered alphabetically by name."""
    stmt = select(McpServer).order_by(McpServer.name.asc(), McpServer.id.asc())
    return list((await session.execute(stmt)).scalars().all())


async def get_server(
    session: AsyncSession,
    mcp_server_id: uuid.UUID,
) -> McpServer | None:
    """Fetch a single MCP server row by ID, or ``None`` if missing."""
    return await session.get(McpServer, mcp_server_id)


async def get_server_by_name(
    session: AsyncSession,
    name: str,
) -> McpServer | None:
    """Fetch a single MCP server row by exact name, or ``None`` if missing."""
    stmt = select(McpServer).where(McpServer.name == name)
    return (await session.execute(stmt)).scalar_one_or_none()


async def update_server(
    session: AsyncSession,
    mcp_server_id: uuid.UUID,
    *,
    name: str | None = None,
    command: str | None = None,
    args: list[str] | None = None,
    env: dict[str, str] | None = None,
    url: str | None = None,
    headers: dict[str, str] | None = None,
    auth_type: str | None = None,
    oauth_scope: Any = UNSET,
    oauth_client_id: Any = UNSET,
    oauth_client_secret: str | None = None,
    enabled: bool | None = None,
) -> McpServer | None:
    """Update mutable fields on an existing MCP server configuration.

    Clears stored OAuth tokens and DCR client metadata automatically whenever
    ``url``, ``oauth_client_id``, or ``auth_type`` changes so stale credentials
    are never sent to a different endpoint or client.
    """
    server = await session.get(McpServer, mcp_server_id)
    if server is None:
        return None

    if name is not None and name != server.name:
        server.name = name
        server.slug = await _generate_unique_slug(
            session, name, exclude_id=mcp_server_id
        )
    if server.transport == "stdio":
        if command is not None:
            server.command = command
        if args is not None:
            server.args = args
        if env is not None:
            server.env = env
    elif server.transport == "streamable_http":
        credentials_invalidated = False
        if url is not None and url != server.url:
            server.url = url
            credentials_invalidated = True
        if headers is not None:
            server.headers = headers
        if auth_type is not None and auth_type != server.auth_type:
            server.auth_type = auth_type
            credentials_invalidated = True
            if auth_type != "oauth":
                server.oauth_scope = None
                server.oauth_client_id = None
                server.oauth_client_secret = None
        if oauth_scope is not UNSET:
            server.oauth_scope = oauth_scope
        if oauth_client_id is not UNSET and oauth_client_id != server.oauth_client_id:
            server.oauth_client_id = oauth_client_id
            credentials_invalidated = True
        if oauth_client_secret is not None:
            server.oauth_client_secret = oauth_client_secret
        if credentials_invalidated:
            server.oauth_tokens = None
            server.oauth_client_info = None
    if enabled is not None:
        server.enabled = enabled
    server.updated_at = utc_now()

    await session.commit()
    await session.refresh(server)
    return server


async def clear_oauth_credentials(
    session: AsyncSession,
    mcp_server_id: uuid.UUID,
) -> McpServer | None:
    """Remove stored OAuth tokens and DCR client info for a server."""
    server = await session.get(McpServer, mcp_server_id)
    if server is None:
        return None
    server.oauth_tokens = None
    server.oauth_client_info = None
    server.updated_at = utc_now()
    await session.commit()
    await session.refresh(server)
    return server


async def delete_server(
    session: AsyncSession,
    mcp_server_id: uuid.UUID,
) -> bool:
    """Delete an MCP server configuration (cascading its approval rules).

    Returns:
        ``True`` if deleted, ``False`` if no matching server existed.
    """
    server = await session.get(McpServer, mcp_server_id)
    if server is None:
        return False
    await session.delete(server)
    await session.commit()
    return True


async def has_approval_rule(
    session: AsyncSession,
    mcp_server_id: uuid.UUID,
    tool_name: str,
) -> bool:
    """Return ``True`` if an 'Always allow' rule exists for ``(mcp_server_id, tool_name)``."""
    stmt = select(ToolApprovalRule.id).where(
        ToolApprovalRule.mcp_server_id == mcp_server_id,
        ToolApprovalRule.tool_name == tool_name,
    )
    return (await session.execute(stmt)).scalar_one_or_none() is not None


async def add_approval_rule(
    session: AsyncSession,
    mcp_server_id: uuid.UUID,
    tool_name: str,
) -> ToolApprovalRule:
    """Create an idempotent 'Always allow' rule for ``(mcp_server_id, tool_name)``."""
    existing_stmt = select(ToolApprovalRule).where(
        ToolApprovalRule.mcp_server_id == mcp_server_id,
        ToolApprovalRule.tool_name == tool_name,
    )
    existing = (await session.execute(existing_stmt)).scalar_one_or_none()
    if existing is not None:
        return existing

    rule = ToolApprovalRule(
        mcp_server_id=mcp_server_id,
        tool_name=tool_name,
        created_at=utc_now(),
    )
    session.add(rule)
    await session.commit()
    await session.refresh(rule)
    return rule


async def list_approval_rules(
    session: AsyncSession,
) -> list[ToolApprovalRuleResponse]:
    """List all saved 'Always allow' rules joined with their server display names."""
    stmt = (
        select(ToolApprovalRule, McpServer.name)
        .join(McpServer, ToolApprovalRule.mcp_server_id == McpServer.id)
        .order_by(McpServer.name.asc(), ToolApprovalRule.tool_name.asc())
    )
    rows = (await session.execute(stmt)).all()
    return [
        ToolApprovalRuleResponse(
            id=rule.id,
            mcp_server_id=rule.mcp_server_id,
            server_name=server_name,
            tool_name=rule.tool_name,
            created_at=rule.created_at,
        )
        for rule, server_name in rows
    ]


async def delete_approval_rule(
    session: AsyncSession,
    rule_id: uuid.UUID,
) -> bool:
    """Revoke a saved 'Always allow' rule by ID."""
    rule = await session.get(ToolApprovalRule, rule_id)
    if rule is None:
        return False
    await session.delete(rule)
    await session.commit()
    return True


async def create_tool_call(
    session: AsyncSession,
    *,
    message_id: uuid.UUID,
    mcp_server_id: uuid.UUID | None,
    server_name: str,
    tool_name: str,
    arguments: dict[str, Any],
    status: ToolCallStatus = "pending_approval",
) -> ToolCall:
    """Insert a tool call audit record linked to an assistant message."""
    tool_call = ToolCall(
        message_id=message_id,
        mcp_server_id=mcp_server_id,
        server_name=server_name,
        tool_name=tool_name,
        arguments=arguments,
        status=status,
        created_at=utc_now(),
    )
    session.add(tool_call)
    await session.commit()
    await session.refresh(tool_call)
    return tool_call


async def update_tool_call(
    session: AsyncSession,
    tool_call_id: uuid.UUID,
    *,
    status: ToolCallStatus,
    result: str | None = None,
    error_detail: str | None = None,
) -> ToolCall | None:
    """Update status and output on an existing tool call record."""
    tool_call = await session.get(ToolCall, tool_call_id)
    if tool_call is None:
        return None
    tool_call.status = status
    if result is not None:
        tool_call.result = result
    if error_detail is not None:
        tool_call.error_detail = error_detail
    if status in ("complete", "denied", "error", "cancelled"):
        tool_call.completed_at = utc_now()
    await session.commit()
    await session.refresh(tool_call)
    return tool_call


async def list_tool_calls_for_messages(
    session: AsyncSession,
    message_ids: list[uuid.UUID],
) -> dict[uuid.UUID, list[ToolCallResponse]]:
    """Batch-load tool calls for multiple messages without N+1 queries."""
    if not message_ids:
        return {}

    stmt = (
        select(ToolCall)
        .where(ToolCall.message_id.in_(message_ids))
        .order_by(ToolCall.created_at.asc(), ToolCall.id.asc())
    )
    rows = (await session.execute(stmt)).scalars().all()
    grouped: dict[uuid.UUID, list[ToolCallResponse]] = defaultdict(list)
    for row in rows:
        grouped[row.message_id].append(ToolCallResponse.model_validate(row))
    return dict(grouped)
