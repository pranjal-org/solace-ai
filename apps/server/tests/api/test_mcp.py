import sys
from collections.abc import AsyncGenerator
from pathlib import Path

from httpx import ASGITransport, AsyncClient
from sqlalchemy.ext.asyncio import AsyncEngine, AsyncSession, async_sessionmaker

from solace.config import Settings
from solace.db.session import get_db_session
from solace.main import create_app
from solace.repositories import mcp as mcp_repo

FIXTURE_SERVER = Path(__file__).resolve().parents[1] / "fixtures" / "echo_mcp_server.py"


async def test_mcp_server_crud_connect_tools_and_secret_masking(
    async_client: AsyncClient,
    db_session: AsyncSession,
) -> None:
    create_res = await async_client.post(
        "/api/mcp/servers",
        json={
            "name": "Echo Local",
            "command": sys.executable,
            "args": [str(FIXTURE_SERVER)],
            "env": {"ECHO_PREFIX": "ok:", "API_TOKEN": "super-secret"},
        },
    )
    assert create_res.status_code == 201
    created = create_res.json()
    mcp_server_id = created["id"]
    assert created["slug"] == "echo_local"
    assert created["status"] == "disconnected"
    assert created["env_keys"] == ["API_TOKEN", "ECHO_PREFIX"]
    assert "super-secret" not in create_res.text

    # Duplicate name returns 409.
    dup_res = await async_client.post(
        "/api/mcp/servers",
        json={"name": "Echo Local", "command": "echo"},
    )
    assert dup_res.status_code == 409

    # Connect and discover tools.
    connect_res = await async_client.post(
        f"/api/mcp/servers/{mcp_server_id}/connect"
    )
    assert connect_res.status_code == 200
    assert connect_res.json()["status"] == "connected"
    assert connect_res.json()["tool_count"] == 2

    tools_res = await async_client.get(f"/api/mcp/servers/{mcp_server_id}/tools")
    assert tools_res.status_code == 200
    tool_names = {t["name"] for t in tools_res.json()}
    assert tool_names == {"echo", "slow_tool"}

    # Seed an approval rule, verify listing and revocation.
    import uuid

    await mcp_repo.add_approval_rule(db_session, uuid.UUID(mcp_server_id), "echo")
    rules_res = await async_client.get("/api/mcp/rules")
    assert rules_res.status_code == 200
    rules = rules_res.json()
    assert len(rules) == 1
    assert rules[0]["mcp_server_id"] == mcp_server_id
    assert rules[0]["tool_name"] == "echo"

    assert (await async_client.delete(f"/api/mcp/rules/{rules[0]['id']}")).status_code == 204
    assert (await async_client.get("/api/mcp/rules")).json() == []

    # Disconnect keeps config intact.
    disconnect_res = await async_client.post(
        f"/api/mcp/servers/{mcp_server_id}/disconnect"
    )
    assert disconnect_res.status_code == 200
    assert disconnect_res.json()["status"] == "disconnected"
    assert disconnect_res.json()["enabled"] is True

    # Delete removes server.
    assert (await async_client.delete(f"/api/mcp/servers/{mcp_server_id}")).status_code == 204
    assert (await async_client.get("/api/mcp/servers")).json() == []


async def test_mcp_hosted_mode_blocks_stdio_and_private_http_allows_https(
    test_engine: AsyncEngine,
    db_session: AsyncSession,
) -> None:
    app = create_app(Settings(_env_file=None, runtime_mode="hosted"))
    session_factory = async_sessionmaker(
        bind=test_engine,
        class_=AsyncSession,
        expire_on_commit=False,
    )

    async def _override_get_db_session() -> AsyncGenerator[AsyncSession, None]:
        async with session_factory() as session:
            yield session

    app.dependency_overrides[get_db_session] = _override_get_db_session
    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://test") as client:
        # Listing stays allowed so hosted users can manage HTTP MCP servers.
        assert (await client.get("/api/mcp/servers")).status_code == 200

        # Local stdio servers remain blocked with 403.
        assert (
            await client.post(
                "/api/mcp/servers",
                json={"name": "Blocked", "transport": "stdio", "command": "echo"},
            )
        ).status_code == 403

        # Private/loopback HTTP URLs blocked in hosted mode (SSRF guard).
        assert (
            await client.post(
                "/api/mcp/servers",
                json={
                    "name": "Local HTTP",
                    "transport": "streamable_http",
                    "url": "http://127.0.0.1:9000/mcp",
                },
            )
        ).status_code == 422

        # Valid HTTPS streamable_http server is accepted and masks header secrets.
        res = await client.post(
            "/api/mcp/servers",
            json={
                "name": "GitHub Remote",
                "transport": "streamable_http",
                "url": "https://api.githubcopilot.com/mcp/",
                "headers": {"Authorization": "Bearer super-secret-http"},
            },
        )
        assert res.status_code == 201
        body = res.json()
        assert body["transport"] == "streamable_http"
        assert body["command"] is None
        assert body["url"] == "https://api.githubcopilot.com/mcp/"
        assert body["header_keys"] == ["Authorization"]
        assert "super-secret-http" not in res.text


async def test_mcp_oauth_crud_masking_callback_and_logout(
    async_client: AsyncClient,
) -> None:
    # stdio servers cannot use OAuth.
    bad_res = await async_client.post(
        "/api/mcp/servers",
        json={
            "name": "Bad OAuth Stdio",
            "transport": "stdio",
            "command": "echo",
            "auth_type": "oauth",
        },
    )
    assert bad_res.status_code == 422

    # Create OAuth HTTP server with pre-registered client secret and verify masking.
    create_res = await async_client.post(
        "/api/mcp/servers",
        json={
            "name": "Notion Remote",
            "transport": "streamable_http",
            "url": "https://mcp.notion.com/mcp",
            "auth_type": "oauth",
            "oauth_scope": "read write",
            "oauth_client_id": "client-123",
            "oauth_client_secret": "ultra-secret-oauth",
        },
    )
    assert create_res.status_code == 201
    created = create_res.json()
    assert created["auth_type"] == "oauth"
    assert created["oauth_scope"] == "read write"
    assert created["oauth_client_id"] == "client-123"
    assert created["oauth_has_client_secret"] is True
    assert created["oauth_status"] == "none"
    assert "ultra-secret-oauth" not in create_res.text
    assert "oauth_tokens" not in create_res.text
    assert "oauth_client_info" not in create_res.text

    server_id = created["id"]

    # Unknown/expired callback state returns 400 HTML page safely.
    cb_res = await async_client.get(
        "/api/mcp/oauth/callback",
        params={"state": "invalid-state", "error_description": "<script>alert(1)</script>"},
    )
    assert cb_res.status_code == 400
    assert "<script>alert(1)</script>" not in cb_res.text
    assert cb_res.headers.get("x-content-type-options") == "nosniff"

    # Disconnect clears OAuth tokens and preserves user-entered client_id/secret flag.
    disconnect_res = await async_client.post(f"/api/mcp/servers/{server_id}/disconnect")
    assert disconnect_res.status_code == 200
    disconnected = disconnect_res.json()
    assert disconnected["oauth_status"] == "none"
    assert disconnected["oauth_client_id"] == "client-123"
    assert disconnected["oauth_has_client_secret"] is True

    # Config exposes callback URL.
    cfg_res = await async_client.get("/api/config")
    assert cfg_res.status_code == 200
    cfg = cfg_res.json()
    assert cfg["oauth_callback_url"].endswith("/api/mcp/oauth/callback")
