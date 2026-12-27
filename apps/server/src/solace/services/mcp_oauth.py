import asyncio
import secrets
import time
import uuid
from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from typing import Literal

from fastapi import Request
from mcp.client.auth import AuthorizationCodeResult, OAuthClientProvider, TokenStorage
from mcp.shared.auth import (
    OAuthClientInformationFull,
    OAuthClientMetadata,
    OAuthToken,
)
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from solace.db.base import utc_now
from solace.db.models import McpServer
from solace.schemas.mcp import McpOAuthStatus

DEFAULT_OAUTH_FLOW_TTL_SECONDS = 300.0
DEFAULT_CALLBACK_WAIT_SECONDS = 15.0

OAuthCallbackOutcome = Literal["connected", "pending", "error", "invalid"]


def _extract_token_bundle(
    raw: dict[str, object] | None,
) -> tuple[dict[str, object] | None, float | None]:
    """Read ``(token_dict, expires_at_epoch)`` from stored ``oauth_tokens`` JSON."""
    if not isinstance(raw, dict):
        return (None, None)
    token_raw = raw.get("token")
    if isinstance(token_raw, dict):
        expires_raw = raw.get("expires_at")
        expires_at = (
            float(expires_raw) if isinstance(expires_raw, (int, float)) else None
        )
        return (token_raw, expires_at)
    return (None, None)


def compute_oauth_status(
    server: McpServer,
    oauth_flow_registry: "OAuthFlowRegistry | None" = None,
) -> McpOAuthStatus:
    """Derive a non-secret OAuth status label for an MCP server row."""
    if server.auth_type != "oauth":
        return "none"
    if oauth_flow_registry is not None and oauth_flow_registry.has_pending(server.id):
        return "pending"

    token_dict, expires_at = _extract_token_bundle(server.oauth_tokens)
    if not token_dict or not token_dict.get("access_token"):
        return "none"
    if expires_at is not None and expires_at <= time.time():
        return "expired"
    return "authorized"


@dataclass(frozen=True, slots=True)
class OAuthCallbackResult:
    """Outcome returned by ``OAuthFlowRegistry.handle_callback()`` for rendering."""

    outcome: OAuthCallbackOutcome
    title: str
    message: str

    @property
    def is_error(self) -> bool:
        return self.outcome in ("error", "invalid")


class DatabaseTokenStorage(TokenStorage):
    """PostgreSQL-backed ``TokenStorage`` for ``mcp.client.auth.OAuthClientProvider``.

    Opens short-lived sessions per call so no DB connection is held open while
    waiting for the user to sign in inside the browser popup.
    """

    def __init__(
        self,
        session_factory: async_sessionmaker[AsyncSession],
        mcp_server_id: uuid.UUID,
        callback_url: str,
    ) -> None:
        self._session_factory = session_factory
        self._mcp_server_id = mcp_server_id
        self._callback_url = callback_url

    async def get_tokens(self) -> OAuthToken | None:
        """Load persisted OAuth tokens for this MCP server, if any."""
        async with self._session_factory() as session:
            server = await session.get(McpServer, self._mcp_server_id)
            if server is None:
                return None
            token_dict, expires_at = _extract_token_bundle(server.oauth_tokens)
            if token_dict is None:
                return None

            token = OAuthToken.model_validate(token_dict)
            if expires_at is not None:
                remaining = int(expires_at - time.time())
                token.expires_in = remaining if remaining > 0 else 0
            return token

    async def set_tokens(self, tokens: OAuthToken) -> None:
        """Persist OAuth tokens (plus absolute expiry timestamp) to PostgreSQL."""
        expires_at: float | None = None
        if tokens.expires_in is not None:
            expires_at = time.time() + max(0, int(tokens.expires_in))

        bundle: dict[str, object] = {
            "token": tokens.model_dump(mode="json"),
            "expires_at": expires_at,
        }
        async with self._session_factory() as session:
            server = await session.get(McpServer, self._mcp_server_id)
            if server is None:
                return
            server.oauth_tokens = bundle
            server.updated_at = utc_now()
            await session.commit()

    async def get_client_info(self) -> OAuthClientInformationFull | None:
        """Return saved DCR client metadata or configured pre-registered client."""
        async with self._session_factory() as session:
            server = await session.get(McpServer, self._mcp_server_id)
            if server is None:
                return None
            if isinstance(server.oauth_client_info, dict):
                return OAuthClientInformationFull.model_validate(
                    server.oauth_client_info
                )
            if server.oauth_client_id:
                return OAuthClientInformationFull(
                    client_id=server.oauth_client_id,
                    client_secret=server.oauth_client_secret,
                    redirect_uris=[self._callback_url],  # type: ignore[list-item]
                    scope=server.oauth_scope,
                )
            return None

    async def set_client_info(self, client_info: OAuthClientInformationFull) -> None:
        """Persist dynamically registered OAuth client metadata to PostgreSQL."""
        async with self._session_factory() as session:
            server = await session.get(McpServer, self._mcp_server_id)
            if server is None:
                return
            server.oauth_client_info = client_info.model_dump(mode="json")
            server.updated_at = utc_now()
            await session.commit()


def _make_oauth_provider(
    *,
    server: McpServer,
    session_factory: async_sessionmaker[AsyncSession],
    callback_url: str,
    redirect_handler: Callable[[str], Awaitable[None]] | None = None,
    callback_handler: Callable[[], Awaitable[AuthorizationCodeResult]] | None = None,
    generate_state: Callable[[], Awaitable[str]] | None = None,
) -> OAuthClientProvider:
    if not server.url:
        raise ValueError(f"MCP server '{server.name}' is missing a URL")

    storage = DatabaseTokenStorage(
        session_factory=session_factory,
        mcp_server_id=server.id,
        callback_url=callback_url,
    )
    metadata = OAuthClientMetadata(
        client_name="solace-ai",
        redirect_uris=[callback_url],  # type: ignore[list-item]
        scope=server.oauth_scope,
    )
    return OAuthClientProvider(
        server_url=server.url,
        client_metadata=metadata,
        storage=storage,
        redirect_handler=redirect_handler,
        callback_handler=callback_handler,
        generate_state=generate_state,
    )


class PendingOAuthFlow:
    """Coordinates one interactive browser sign-in with its background MCP session.

    Lifecycle:
    1. ``build_provider()`` wires ``mcp.client.auth.OAuthClientProvider`` to this flow.
    2. The SDK discovers metadata, registers the client (DCR), and invokes
       ``redirect_handler(auth_url)`` -> unblocks ``wait_for_redirect()``.
    3. The SDK pauses in ``callback_handler()`` until ``deliver_callback()``
       supplies the authorization ``code`` from ``GET /api/mcp/oauth/callback``.
    4. The SDK exchanges ``code`` + PKCE ``code_verifier`` for access/refresh
       tokens and saves them via ``DatabaseTokenStorage.set_tokens()``.
    5. ``McpManager`` calls ``mark_connected()`` or ``mark_failed()``, unblocking
       ``wait_for_completion()`` so the callback page can report the final result.
    """

    def __init__(
        self,
        *,
        state: str,
        mcp_server_id: uuid.UUID,
        server_name: str,
        ttl_seconds: float,
    ) -> None:
        self.state = state
        self.mcp_server_id = mcp_server_id
        self.server_name = server_name
        self._expires_at = time.monotonic() + ttl_seconds
        self._redirect_url_future: asyncio.Future[str] = (
            asyncio.get_running_loop().create_future()
        )
        self._callback_future: asyncio.Future[AuthorizationCodeResult] = (
            asyncio.get_running_loop().create_future()
        )
        self._done_event = asyncio.Event()
        self._outcome: OAuthCallbackOutcome = "pending"
        self._error: str | None = None
        self._consumed = False

    @property
    def is_done(self) -> bool:
        return self._done_event.is_set()

    @property
    def is_expired(self) -> bool:
        return self._expires_at <= time.monotonic()

    @property
    def is_consumed(self) -> bool:
        return self._consumed

    def matches_state(self, candidate: str) -> bool:
        return secrets.compare_digest(self.state.encode(), candidate.encode())

    def build_provider(
        self,
        *,
        server: McpServer,
        session_factory: async_sessionmaker[AsyncSession],
        callback_url: str,
    ) -> OAuthClientProvider:
        """Create an ``OAuthClientProvider`` wired to this interactive flow."""

        async def _redirect_handler(authorization_url: str) -> None:
            if not self._redirect_url_future.done():
                self._redirect_url_future.set_result(authorization_url)

        async def _callback_handler() -> AuthorizationCodeResult:
            remaining = max(1.0, self._expires_at - time.monotonic())
            return await asyncio.wait_for(self._callback_future, timeout=remaining)

        async def _generate_state() -> str:
            return self.state

        return _make_oauth_provider(
            server=server,
            session_factory=session_factory,
            callback_url=callback_url,
            redirect_handler=_redirect_handler,
            callback_handler=_callback_handler,
            generate_state=_generate_state,
        )

    async def wait_for_redirect(self, timeout: float) -> str:
        """Wait until the SDK produces the provider consent URL."""
        return await asyncio.wait_for(
            asyncio.shield(self._redirect_url_future),
            timeout=timeout,
        )

    def deliver_callback(
        self,
        *,
        code: str | None,
        iss: str | None,
        error: str | None,
    ) -> None:
        """Deliver the provider's redirect parameters once to the paused SDK task."""
        self._consumed = True
        if error or not code:
            msg = error or "Authorization callback did not include a code."
            self.mark_failed(msg)
            if not self._callback_future.done():
                self._callback_future.set_exception(RuntimeError(msg))
            return

        if not self._callback_future.done():
            self._callback_future.set_result(
                AuthorizationCodeResult(code=code, state=self.state, iss=iss)
            )

    def mark_connected(self) -> None:
        """Record that token exchange and MCP handshake succeeded."""
        self._outcome = "connected"
        self._error = None
        self._done_event.set()
        if self._consumed:
            self._expires_at = min(self._expires_at, time.monotonic() + 30.0)

    def mark_failed(self, error: str) -> None:
        """Record a terminal failure and unblock any waiter."""
        self._outcome = "error"
        self._error = error
        if not self._redirect_url_future.done():
            self._redirect_url_future.set_exception(RuntimeError(error))
        self._done_event.set()
        if self._consumed:
            self._expires_at = min(self._expires_at, time.monotonic() + 30.0)

    def cancel(self, reason: str = "OAuth sign-in was cancelled.") -> None:
        """Cancel any in-flight redirect or callback wait."""
        self._outcome = "error"
        self._error = reason
        if not self._callback_future.done():
            self._callback_future.cancel()
        if not self._redirect_url_future.done():
            self._redirect_url_future.cancel()
        self._done_event.set()

    async def wait_for_completion(self, timeout: float) -> OAuthCallbackResult:
        """Wait for token exchange + MCP handshake to finish and return a summary."""
        if not self._done_event.is_set():
            try:
                await asyncio.wait_for(self._done_event.wait(), timeout=timeout)
            except TimeoutError:
                return OAuthCallbackResult(
                    outcome="pending",
                    title="Finishing sign-in...",
                    message=f"You can close this window and check {self.server_name} in solace-ai.",
                )

        if self._outcome == "connected":
            return OAuthCallbackResult(
                outcome="connected",
                title=f"Connected to {self.server_name}",
                message="Sign-in succeeded. You can close this window and return to solace-ai.",
            )

        return OAuthCallbackResult(
            outcome="error",
            title="Sign-in failed",
            message=self._error or "Could not complete token exchange.",
        )


class OAuthFlowRegistry:
    """In-memory registry of active interactive MCP OAuth sign-in flows."""

    def __init__(self, ttl_seconds: float = DEFAULT_OAUTH_FLOW_TTL_SECONDS) -> None:
        self._ttl_seconds = ttl_seconds
        self._flows: dict[str, PendingOAuthFlow] = {}

    def _sweep_expired(self) -> None:
        expired_states = [
            state for state, flow in self._flows.items() if flow.is_expired
        ]
        for state in expired_states:
            flow = self._flows.pop(state)
            if not flow.is_done:
                flow.cancel("OAuth sign-in timed out. Please try again.")

    def create_flow(
        self,
        *,
        mcp_server_id: uuid.UUID,
        server_name: str,
    ) -> PendingOAuthFlow:
        """Create and register a new pending flow, superseding any existing one."""
        self._sweep_expired()
        self.cancel(mcp_server_id)

        state = secrets.token_urlsafe(32)
        flow = PendingOAuthFlow(
            state=state,
            mcp_server_id=mcp_server_id,
            server_name=server_name,
            ttl_seconds=self._ttl_seconds,
        )
        self._flows[state] = flow
        return flow

    def has_pending(self, mcp_server_id: uuid.UUID) -> bool:
        """Return ``True`` if an unexpired, incomplete flow exists for the server."""
        self._sweep_expired()
        return any(
            flow.mcp_server_id == mcp_server_id and not flow.is_done
            for flow in self._flows.values()
        )

    def cancel(self, mcp_server_id: uuid.UUID) -> None:
        """Cancel and remove any pending OAuth flow for the given server."""
        matching = [
            state
            for state, flow in self._flows.items()
            if flow.mcp_server_id == mcp_server_id
        ]
        for state in matching:
            flow = self._flows.pop(state, None)
            if flow is not None:
                flow.cancel()

    async def handle_callback(
        self,
        *,
        state: str,
        code: str | None = None,
        iss: str | None = None,
        error: str | None = None,
        wait_timeout: float = DEFAULT_CALLBACK_WAIT_SECONDS,
    ) -> OAuthCallbackResult:
        """Validate callback ``state``, hand ``code`` to the SDK, and await outcome."""
        if not state:
            return OAuthCallbackResult(
                outcome="invalid",
                title="Sign-in failed",
                message="Missing OAuth state parameter.",
            )

        self._sweep_expired()
        flow = self._flows.get(state)
        if flow is None or flow.is_consumed or not flow.matches_state(state):
            return OAuthCallbackResult(
                outcome="invalid",
                title="Sign-in link expired",
                message=(
                    "This OAuth callback is invalid, expired, or was already used. "
                    "Please click Sign in again in solace-ai."
                ),
            )

        flow.deliver_callback(code=code, iss=iss, error=error)
        return await flow.wait_for_completion(timeout=wait_timeout)


def build_readonly_oauth_provider(
    *,
    server: McpServer,
    session_factory: async_sessionmaker[AsyncSession],
    callback_url: str,
) -> OAuthClientProvider:
    """Create a non-interactive ``OAuthClientProvider`` using stored tokens only."""
    return _make_oauth_provider(
        server=server,
        session_factory=session_factory,
        callback_url=callback_url,
    )


def get_oauth_flow_registry(request: Request) -> OAuthFlowRegistry:
    """Return the application-scoped ``OAuthFlowRegistry`` stored on app state."""
    return request.app.state.oauth_flow_registry
