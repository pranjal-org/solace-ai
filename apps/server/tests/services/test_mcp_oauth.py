import base64
import hashlib
import json
import threading
import time
import uuid
from http.server import BaseHTTPRequestHandler, HTTPServer
from urllib.parse import parse_qs, urlencode, urlparse

import pytest
from mcp.shared.auth import OAuthClientInformationFull, OAuthToken
from sqlalchemy.ext.asyncio import AsyncEngine, AsyncSession, async_sessionmaker

from solace.db.models import McpServer
from solace.repositories import mcp as mcp_repo
from solace.services.mcp_manager import McpConnectionError, McpManager, qualify_tool_name
from solace.services.mcp_oauth import (
    DatabaseTokenStorage,
    OAuthFlowRegistry,
    compute_oauth_status,
)


async def test_database_token_storage_round_trip_and_fallback(
    test_engine: AsyncEngine,
    db_session: AsyncSession,
) -> None:
    session_factory = async_sessionmaker(
        bind=test_engine,
        class_=AsyncSession,
        expire_on_commit=False,
    )
    server = await mcp_repo.create_server(
        db_session,
        name="OAuth Test",
        transport="streamable_http",
        url="https://mcp.example.com/mcp",
        auth_type="oauth",
        oauth_scope="read:items",
        oauth_client_id="pre-reg-id",
        oauth_client_secret="pre-reg-secret",
    )
    assert compute_oauth_status(server) == "none"

    storage = DatabaseTokenStorage(
        session_factory=session_factory,
        mcp_server_id=server.id,
        callback_url="http://127.0.0.1:8000/api/mcp/oauth/callback",
    )

    # Pre-registered client fallback when DCR client info is absent.
    client_info = await storage.get_client_info()
    assert client_info is not None
    assert client_info.client_id == "pre-reg-id"
    assert client_info.client_secret == "pre-reg-secret"

    # Saving DCR client info overrides fallback.
    dcr_info = OAuthClientInformationFull(
        client_id="dcr-id",
        client_secret="dcr-secret",
        redirect_uris=["http://127.0.0.1:8000/api/mcp/oauth/callback"],  # type: ignore[list-item]
    )
    await storage.set_client_info(dcr_info)
    loaded_info = await storage.get_client_info()
    assert loaded_info is not None
    assert loaded_info.client_id == "dcr-id"

    # Token persistence preserves remaining TTL and reflects authorized status.
    await storage.set_tokens(
        OAuthToken(
            access_token="access-123",
            refresh_token="refresh-456",
            expires_in=3600,
            scope="read:items",
        )
    )
    loaded_tokens = await storage.get_tokens()
    assert loaded_tokens is not None
    assert loaded_tokens.access_token == "access-123"
    assert loaded_tokens.refresh_token == "refresh-456"
    assert loaded_tokens.expires_in is not None
    assert 3500 <= loaded_tokens.expires_in <= 3600

    await db_session.refresh(server)
    assert compute_oauth_status(server) == "authorized"

    # Changing URL clears stale OAuth tokens and DCR client info.
    updated = await mcp_repo.update_server(
        db_session,
        server.id,
        url="https://other.example.com/mcp",
    )
    assert updated is not None
    assert updated.oauth_tokens is None
    assert updated.oauth_client_info is None
    assert compute_oauth_status(updated) == "none"

    # Expired token bundle reports 'expired'.
    updated.oauth_tokens = {
        "token": {"access_token": "old-tok", "token_type": "Bearer"},
        "expires_at": time.time() - 60,
    }
    assert compute_oauth_status(updated) == "expired"


async def test_oauth_flow_registry_ttl_and_replay_protection() -> None:
    registry = OAuthFlowRegistry(ttl_seconds=0.15)
    server_id = uuid.uuid4()
    flow = registry.create_flow(
        mcp_server_id=server_id,
        server_name="Demo",
    )
    assert registry.has_pending(server_id) is True

    # Unknown state is rejected.
    invalid = await registry.handle_callback(state="wrong-state", code="abc")
    assert invalid.outcome == "invalid"

    # Valid state delivers once and rejects replays.
    result = await registry.handle_callback(
        state=flow.state, code="code-123", wait_timeout=0.05
    )
    assert result.outcome == "pending"

    replay = await registry.handle_callback(state=flow.state, code="code-999")
    assert replay.outcome == "invalid"

    flow.mark_connected()
    assert registry.has_pending(server_id) is False


async def test_oauth_full_pkce_dcr_connect_and_reuse(
    test_engine: AsyncEngine,
    db_session: AsyncSession,
) -> None:
    """End-to-end test against a local mock OAuth 2.1 + DCR + Streamable HTTP MCP server."""
    state_bag: dict[str, str] = {}

    class _MockOAuthMcpHandler(BaseHTTPRequestHandler):
        def log_message(self, format: str, *args: object) -> None:
            return

        def _base_url(self) -> str:
            return f"http://127.0.0.1:{self.server.server_port}"  # type: ignore[attr-defined]

        def _send_json(
            self, status_code: int, payload: dict[str, object], headers: dict[str, str] | None = None
        ) -> None:
            encoded = json.dumps(payload).encode("utf-8")
            self.send_response(status_code)
            self.send_header("Content-Type", "application/json")
            if headers:
                for key, value in headers.items():
                    self.send_header(key, value)
            self.send_header("Content-Length", str(len(encoded)))
            self.end_headers()
            self.wfile.write(encoded)

        def do_GET(self) -> None:
            base = self._base_url()
            if self.path.startswith("/.well-known/oauth-protected-resource"):
                self._send_json(
                    200,
                    {
                        "resource": f"{base}/mcp",
                        "authorization_servers": [base],
                    },
                )
                return
            if self.path.startswith("/.well-known/oauth-authorization-server"):
                self._send_json(
                    200,
                    {
                        "issuer": base,
                        "authorization_endpoint": f"{base}/authorize",
                        "token_endpoint": f"{base}/token",
                        "registration_endpoint": f"{base}/register",
                        "response_types_supported": ["code"],
                        "grant_types_supported": ["authorization_code", "refresh_token"],
                        "code_challenge_methods_supported": ["S256"],
                    },
                )
                return
            self.send_response(404)
            self.end_headers()

        def do_DELETE(self) -> None:
            self.send_response(200)
            self.end_headers()

        def do_POST(self) -> None:
            base = self._base_url()
            length = int(self.headers.get("Content-Length", "0"))
            raw = self.rfile.read(length).decode("utf-8")

            if self.path == "/register":
                req = json.loads(raw)
                self._send_json(
                    201,
                    {
                        "client_id": "mock-client-1",
                        "redirect_uris": req.get("redirect_uris", []),
                        "token_endpoint_auth_method": "none",
                    },
                )
                return

            if self.path == "/token":
                form = parse_qs(raw)
                verifier = form.get("code_verifier", [""])[0]
                code = form.get("code", [""])[0]
                expected_challenge = state_bag.get("code_challenge", "")
                computed = (
                    base64.urlsafe_b64encode(hashlib.sha256(verifier.encode()).digest())
                    .rstrip(b"=")
                    .decode()
                )
                if code != "valid-auth-code" or computed != expected_challenge:
                    self._send_json(400, {"error": "invalid_grant"})
                    return
                self._send_json(
                    200,
                    {
                        "access_token": "oauth-access-token",
                        "token_type": "Bearer",
                        "expires_in": 3600,
                        "refresh_token": "oauth-refresh-token",
                    },
                )
                return

            # MCP endpoint requires Bearer oauth-access-token.
            auth = self.headers.get("Authorization")
            if auth != "Bearer oauth-access-token":
                self._send_json(
                    401,
                    {"error": "unauthorized"},
                    headers={
                        "WWW-Authenticate": (
                            f'Bearer resource_metadata="{base}/.well-known/oauth-protected-resource"'
                        )
                    },
                )
                return

            body = json.loads(raw)
            req_id = body.get("id")
            if req_id is None:
                self.send_response(202)
                self.end_headers()
                return

            method = body.get("method")
            if method == "initialize":
                payload = {
                    "jsonrpc": "2.0",
                    "id": req_id,
                    "result": {
                        "protocolVersion": body.get("params", {}).get(
                            "protocolVersion", "2025-03-26"
                        ),
                        "capabilities": {"tools": {}},
                        "serverInfo": {"name": "oauth-mcp", "version": "1.0.0"},
                    },
                }
            elif method == "tools/list":
                payload = {
                    "jsonrpc": "2.0",
                    "id": req_id,
                    "result": {
                        "tools": [
                            {
                                "name": "whoami",
                                "description": "Return authenticated user",
                                "inputSchema": {"type": "object", "properties": {}},
                            }
                        ]
                    },
                }
            elif method == "tools/call":
                payload = {
                    "jsonrpc": "2.0",
                    "id": req_id,
                    "result": {
                        "content": [{"type": "text", "text": "authenticated-user"}],
                        "isError": False,
                    },
                }
            else:
                payload = {
                    "jsonrpc": "2.0",
                    "id": req_id,
                    "error": {"code": -32601, "message": "Method not found"},
                }
            self._send_json(200, payload, headers={"Mcp-Session-Id": "oauth-sess-1"})

    http_server = HTTPServer(("127.0.0.1", 0), _MockOAuthMcpHandler)
    port = http_server.server_port
    thread = threading.Thread(target=http_server.serve_forever, daemon=True)
    thread.start()

    session_factory = async_sessionmaker(
        bind=test_engine,
        class_=AsyncSession,
        expire_on_commit=False,
    )
    registry = OAuthFlowRegistry()
    manager = McpManager(
        default_timeout_seconds=10,
        oauth_callback_url="http://127.0.0.1:8000/api/mcp/oauth/callback",
    )

    try:
        server = await mcp_repo.create_server(
            db_session,
            name="Mock OAuth MCP",
            transport="streamable_http",
            url=f"http://127.0.0.1:{port}/mcp",
            auth_type="oauth",
        )

        # Non-interactive connect fails fast when no tokens exist.
        with pytest.raises(McpConnectionError, match="OAuth sign-in required"):
            await manager.connect_server(server, session_factory=session_factory)

        # Start interactive OAuth flow -> returns authorization URL with PKCE + state.
        flow = registry.create_flow(
            mcp_server_id=server.id,
            server_name=server.name,
        )
        auth_url = await manager.start_oauth_connect(
            server,
            oauth_flow=flow,
            session_factory=session_factory,
        )
        parsed = urlparse(auth_url)
        qs = parse_qs(parsed.query)
        assert qs["code_challenge_method"] == ["S256"]
        assert qs["client_id"] == ["mock-client-1"]
        state = qs["state"][0]
        state_bag["code_challenge"] = qs["code_challenge"][0]

        # Simulate browser callback completing -> SDK exchanges code for tokens.
        cb_result = await registry.handle_callback(
            state=state,
            code="valid-auth-code",
            iss=f"http://127.0.0.1:{port}",
            wait_timeout=10.0,
        )
        assert cb_result.outcome == "connected"

        status, count, err = manager.get_status(server.id)
        assert status == "connected"
        assert count == 1
        assert err is None

        # Call tool through OAuth-authenticated session.
        res = await manager.call_tool(qualify_tool_name(server.slug, "whoami"), {})
        assert res.text == "authenticated-user"

        # Disconnect and reconnect non-interactively using persisted Postgres tokens!
        await manager.disconnect_server(server.id)
        await db_session.refresh(server)
        assert compute_oauth_status(server) == "authorized"
        tools = await manager.connect_server(server, session_factory=session_factory)
        assert [t.name for t in tools] == ["whoami"]
    finally:
        await manager.close_all()
        http_server.shutdown()
        http_server.server_close()
