import uuid

from fastapi import APIRouter, Depends, HTTPException, Request, Response, status
from fastapi.responses import HTMLResponse
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from solace.api.oauth_callback_page import render_oauth_callback_html
from solace.config import Settings, get_settings
from solace.db.models import McpServer
from solace.db.session import get_db_session, get_db_session_factory
from solace.repositories import mcp as mcp_repo
from solace.schemas.mcp import (
    McpOAuthStartResponse,
    McpServerCreateRequest,
    McpServerResponse,
    McpServerUpdateRequest,
    McpToolInfo,
    ToolApprovalRuleResponse,
)
from solace.services.mcp_manager import (
    McpConnectionError,
    McpManager,
    get_mcp_manager,
    validate_http_mcp_url,
)
from solace.services.mcp_oauth import (
    OAuthFlowRegistry,
    compute_oauth_status,
    get_oauth_flow_registry,
)

router = APIRouter(prefix="/api/mcp", tags=["mcp"])


def _get_settings(http_request: Request) -> Settings:
    return getattr(http_request.app.state, "settings", None) or get_settings()


def _require_local_mcp_enabled(http_request: Request) -> None:
    """Block local ``stdio`` MCP actions when disabled (e.g., hosted mode)."""
    cfg = _get_settings(http_request)
    if not cfg.local_mcp_enabled:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Local stdio MCP servers are disabled in this runtime mode",
        )


def _validate_http_url_or_422(http_request: Request, url: str) -> None:
    """Validate HTTP MCP URL against the active SSRF policy or raise 422."""
    cfg = _get_settings(http_request)
    try:
        validate_http_mcp_url(url, is_hosted=cfg.runtime_mode == "hosted")
    except ValueError as exc:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail=str(exc),
        ) from exc


def _to_server_response(
    server: McpServer,
    mcp_manager: McpManager,
    oauth_flow_registry: OAuthFlowRegistry | None = None,
) -> McpServerResponse:
    """Serialize an ``McpServer`` row with live status and masked secrets."""
    live_status, tool_count, error_detail = mcp_manager.get_status(server.id)
    auth_type = "oauth" if server.auth_type == "oauth" else "none"
    return McpServerResponse(
        id=server.id,
        name=server.name,
        slug=server.slug,
        transport=server.transport,  # type: ignore[arg-type]
        command=server.command,
        args=list(server.args or []),
        env_keys=sorted((server.env or {}).keys()),
        url=server.url,
        header_keys=sorted((server.headers or {}).keys()),
        auth_type=auth_type,  # type: ignore[arg-type]
        oauth_scope=server.oauth_scope,
        oauth_client_id=server.oauth_client_id,
        oauth_has_client_secret=bool(server.oauth_client_secret),
        oauth_status=compute_oauth_status(server, oauth_flow_registry),
        enabled=server.enabled,
        status=live_status,
        tool_count=tool_count,
        error_detail=error_detail,
        created_at=server.created_at,
        updated_at=server.updated_at,
    )


@router.get("/servers", response_model=list[McpServerResponse])
async def list_mcp_servers(
    session: AsyncSession = Depends(get_db_session),
    mcp_manager: McpManager = Depends(get_mcp_manager),
    oauth_flow_registry: OAuthFlowRegistry = Depends(get_oauth_flow_registry),
) -> list[McpServerResponse]:
    """List configured MCP servers with live status and masked secrets."""
    servers = await mcp_repo.list_servers(session)
    return [
        _to_server_response(server, mcp_manager, oauth_flow_registry)
        for server in servers
    ]


@router.post(
    "/servers",
    response_model=McpServerResponse,
    status_code=status.HTTP_201_CREATED,
)
async def create_mcp_server(
    request: McpServerCreateRequest,
    http_request: Request,
    session: AsyncSession = Depends(get_db_session),
    mcp_manager: McpManager = Depends(get_mcp_manager),
    oauth_flow_registry: OAuthFlowRegistry = Depends(get_oauth_flow_registry),
) -> McpServerResponse:
    """Register a new ``stdio`` or ``streamable_http`` MCP server configuration."""
    if request.transport == "stdio":
        _require_local_mcp_enabled(http_request)
    elif request.transport == "streamable_http" and request.url is not None:
        _validate_http_url_or_422(http_request, request.url)

    if await mcp_repo.get_server_by_name(session, request.name) is not None:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=f"An MCP server named '{request.name}' already exists",
        )
    server = await mcp_repo.create_server(
        session,
        name=request.name,
        transport=request.transport,
        command=request.command,
        args=request.args,
        env=request.env,
        url=request.url,
        headers=request.headers,
        auth_type=request.auth_type,
        oauth_scope=request.oauth_scope,
        oauth_client_id=request.oauth_client_id,
        oauth_client_secret=request.oauth_client_secret,
        enabled=request.enabled,
    )
    return _to_server_response(server, mcp_manager, oauth_flow_registry)


@router.patch("/servers/{mcp_server_id}", response_model=McpServerResponse)
async def update_mcp_server(
    mcp_server_id: uuid.UUID,
    request: McpServerUpdateRequest,
    http_request: Request,
    session: AsyncSession = Depends(get_db_session),
    mcp_manager: McpManager = Depends(get_mcp_manager),
    oauth_flow_registry: OAuthFlowRegistry = Depends(get_oauth_flow_registry),
) -> McpServerResponse:
    """Update an MCP server configuration and disconnect if disabled or re-targeted."""
    existing = await mcp_repo.get_server(session, mcp_server_id)
    if existing is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="MCP server not found",
        )
    if existing.transport == "stdio":
        _require_local_mcp_enabled(http_request)
        if request.auth_type is not None and request.auth_type != "none":
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
                detail="OAuth is only supported for streamable_http MCP servers",
            )
    elif existing.transport == "streamable_http" and request.url is not None:
        _validate_http_url_or_422(http_request, request.url)

    if request.name is not None and request.name != existing.name:
        conflict = await mcp_repo.get_server_by_name(session, request.name)
        if conflict is not None and conflict.id != mcp_server_id:
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail=f"An MCP server named '{request.name}' already exists",
            )

    fields_set = request.model_fields_set
    credentials_changed = (
        (request.url is not None and request.url != existing.url)
        or (request.auth_type is not None and request.auth_type != existing.auth_type)
        or (
            "oauth_client_id" in fields_set
            and request.oauth_client_id != existing.oauth_client_id
        )
    )

    updated = await mcp_repo.update_server(
        session,
        mcp_server_id,
        name=request.name,
        command=request.command,
        args=request.args,
        env=request.env,
        url=request.url,
        headers=request.headers,
        auth_type=request.auth_type,
        oauth_scope=(
            request.oauth_scope if "oauth_scope" in fields_set else mcp_repo.UNSET
        ),
        oauth_client_id=(
            request.oauth_client_id
            if "oauth_client_id" in fields_set
            else mcp_repo.UNSET
        ),
        oauth_client_secret=request.oauth_client_secret,
        enabled=request.enabled,
    )
    assert updated is not None

    if not updated.enabled or credentials_changed:
        oauth_flow_registry.cancel(mcp_server_id)
        await mcp_manager.disconnect_server(mcp_server_id)
    return _to_server_response(updated, mcp_manager, oauth_flow_registry)


@router.delete("/servers/{mcp_server_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_mcp_server(
    mcp_server_id: uuid.UUID,
    http_request: Request,
    session: AsyncSession = Depends(get_db_session),
    mcp_manager: McpManager = Depends(get_mcp_manager),
    oauth_flow_registry: OAuthFlowRegistry = Depends(get_oauth_flow_registry),
) -> Response:
    """Disconnect and delete an MCP server configuration (cascading saved rules)."""
    existing = await mcp_repo.get_server(session, mcp_server_id)
    if existing is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="MCP server not found",
        )
    if existing.transport == "stdio":
        _require_local_mcp_enabled(http_request)

    oauth_flow_registry.cancel(mcp_server_id)
    await mcp_manager.disconnect_server(mcp_server_id)
    await mcp_repo.delete_server(session, mcp_server_id)
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.post("/servers/{mcp_server_id}/connect", response_model=McpServerResponse)
async def connect_mcp_server(
    mcp_server_id: uuid.UUID,
    http_request: Request,
    session: AsyncSession = Depends(get_db_session),
    session_factory: async_sessionmaker[AsyncSession] = Depends(
        get_db_session_factory
    ),
    mcp_manager: McpManager = Depends(get_mcp_manager),
    oauth_flow_registry: OAuthFlowRegistry = Depends(get_oauth_flow_registry),
) -> McpServerResponse:
    """Connect to the MCP server, perform handshake, and discover tools."""
    server = await mcp_repo.get_server(session, mcp_server_id)
    if server is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="MCP server not found",
        )
    if server.transport == "stdio":
        _require_local_mcp_enabled(http_request)
    elif server.transport == "streamable_http" and server.url is not None:
        _validate_http_url_or_422(http_request, server.url)

    try:
        await mcp_manager.connect_server(server, session_factory=session_factory)
    except McpConnectionError as exc:
        raise HTTPException(
            status_code=status.HTTP_502_BAD_GATEWAY,
            detail=str(exc),
        ) from exc
    await session.refresh(server)
    return _to_server_response(server, mcp_manager, oauth_flow_registry)


@router.post("/servers/{mcp_server_id}/disconnect", response_model=McpServerResponse)
async def disconnect_mcp_server(
    mcp_server_id: uuid.UUID,
    session: AsyncSession = Depends(get_db_session),
    mcp_manager: McpManager = Depends(get_mcp_manager),
    oauth_flow_registry: OAuthFlowRegistry = Depends(get_oauth_flow_registry),
) -> McpServerResponse:
    """Stop the active MCP server session (and clear stored OAuth tokens)."""
    server = await mcp_repo.get_server(session, mcp_server_id)
    if server is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="MCP server not found",
        )
    oauth_flow_registry.cancel(mcp_server_id)
    await mcp_manager.disconnect_server(mcp_server_id)
    if server.auth_type == "oauth":
        updated = await mcp_repo.clear_oauth_credentials(session, mcp_server_id)
        assert updated is not None
        server = updated
    return _to_server_response(server, mcp_manager, oauth_flow_registry)


@router.post(
    "/servers/{mcp_server_id}/oauth/start",
    response_model=McpOAuthStartResponse,
)
async def start_mcp_oauth(
    mcp_server_id: uuid.UUID,
    http_request: Request,
    session: AsyncSession = Depends(get_db_session),
    session_factory: async_sessionmaker[AsyncSession] = Depends(
        get_db_session_factory
    ),
    mcp_manager: McpManager = Depends(get_mcp_manager),
    oauth_flow_registry: OAuthFlowRegistry = Depends(get_oauth_flow_registry),
) -> McpOAuthStartResponse:
    """Initiate an OAuth 2.1 + PKCE sign-in flow and return the consent URL."""
    server = await mcp_repo.get_server(session, mcp_server_id)
    if server is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="MCP server not found",
        )
    if server.transport != "streamable_http" or server.auth_type != "oauth":
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail="Server is not configured for OAuth authentication",
        )
    if not server.enabled:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail="Enable this MCP server before signing in",
        )
    if server.url is not None:
        _validate_http_url_or_422(http_request, server.url)

    flow = oauth_flow_registry.create_flow(
        mcp_server_id=server.id,
        server_name=server.name,
    )
    try:
        auth_url = await mcp_manager.start_oauth_connect(
            server,
            oauth_flow=flow,
            session_factory=session_factory,
        )
    except McpConnectionError as exc:
        raise HTTPException(
            status_code=status.HTTP_502_BAD_GATEWAY,
            detail=str(exc),
        ) from exc

    return McpOAuthStartResponse(authorization_url=auth_url)


@router.get("/oauth/callback", response_class=HTMLResponse)
async def oauth_callback(
    state: str = "",
    code: str | None = None,
    iss: str | None = None,
    error: str | None = None,
    error_description: str | None = None,
    oauth_flow_registry: OAuthFlowRegistry = Depends(get_oauth_flow_registry),
) -> HTMLResponse:
    """Receive the OAuth provider redirect and render the popup completion page.

    ``code`` is NOT exchanged here. ``handle_callback()`` delivers it to the
    paused background task running ``mcp.client.auth.OAuthClientProvider``,
    which exchanges ``code`` + PKCE ``code_verifier`` at the token endpoint and
    persists access/refresh tokens via ``DatabaseTokenStorage.set_tokens()``.
    """
    result = await oauth_flow_registry.handle_callback(
        state=state,
        code=code,
        iss=iss,
        error=error_description or error,
    )
    return render_oauth_callback_html(result)


@router.get("/servers/{mcp_server_id}/tools", response_model=list[McpToolInfo])
async def list_mcp_server_tools(
    mcp_server_id: uuid.UUID,
    session: AsyncSession = Depends(get_db_session),
    mcp_manager: McpManager = Depends(get_mcp_manager),
) -> list[McpToolInfo]:
    """Return tools discovered on a connected MCP server."""
    server = await mcp_repo.get_server(session, mcp_server_id)
    if server is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="MCP server not found",
        )
    return mcp_manager.get_server_tools(mcp_server_id)


@router.get("/rules", response_model=list[ToolApprovalRuleResponse])
async def list_tool_approval_rules(
    session: AsyncSession = Depends(get_db_session),
) -> list[ToolApprovalRuleResponse]:
    """List all saved 'Always allow' tool approval rules."""
    return await mcp_repo.list_approval_rules(session)


@router.delete("/rules/{rule_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_tool_approval_rule(
    rule_id: uuid.UUID,
    session: AsyncSession = Depends(get_db_session),
) -> Response:
    """Revoke a saved 'Always allow' tool approval rule."""
    deleted = await mcp_repo.delete_approval_rule(session, rule_id)
    if not deleted:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Approval rule not found",
        )
    return Response(status_code=status.HTTP_204_NO_CONTENT)
