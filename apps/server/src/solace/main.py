import asyncio
import logging
import sys
from collections.abc import AsyncGenerator
from contextlib import asynccontextmanager

import logfire
from fastapi import FastAPI, Request, status
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from pydantic import BaseModel

from solace.api.approvals import router as approvals_router
from solace.api.mcp import router as mcp_router
from solace.api.runs import router as runs_router
from solace.api.threads import router as threads_router
from solace.config import RuntimeMode, Settings, get_settings
from solace.db.session import dispose_engine, get_session_factory
from solace.repositories import mcp as mcp_repo
from solace.services.approvals import ApprovalRegistry
from solace.services.mcp_manager import (
    McpConnectionError,
    McpManager,
    validate_http_mcp_url,
)
from solace.services.mcp_oauth import OAuthFlowRegistry
from solace.services.runs import RunRegistry

logger = logging.getLogger(__name__)
_logfire_configured = False
_HTTP_RETRY_DELAY_SECONDS = 2.0


def _configure_logfire(cfg: Settings) -> None:
    """Configure Logfire and global OpenTelemetry instrumentors once per process."""
    global _logfire_configured
    if _logfire_configured:
        return
    logfire.configure(
        token=cfg.logfire_token,
        service_name="solace-ai",
        environment=cfg.runtime_mode,
        send_to_logfire=False if "pytest" in sys.modules else "if-token-present",
        console=False,
    )
    _logfire_configured = True


class HealthResponse(BaseModel):
    """Response body for the liveness health check endpoint."""

    status: str


class ConfigResponse(BaseModel):
    """Non-secret runtime metadata returned to web and desktop clients."""

    runtime_mode: RuntimeMode
    provider: str
    model: str
    deep_research_provider: str
    deep_research_model: str
    oauth_callback_url: str
    features: dict[str, bool]


async def _auto_connect_mcp_servers(
    cfg: Settings,
    mcp_manager: McpManager,
    session_factory=None,
) -> None:
    """Connect enabled MCP servers on startup without blocking or crashing FastAPI."""
    factory = session_factory or get_session_factory()
    try:
        async with factory() as session:
            servers = await mcp_repo.list_servers(session)
    except Exception:
        logger.warning("Skipping MCP auto-connect: failed to load servers", exc_info=True)
        return

    async def _connect_one(server) -> None:
        if not server.enabled:
            return
        if server.transport == "stdio" and not cfg.local_mcp_enabled:
            return
        if server.auth_type == "oauth" and not server.oauth_tokens:
            return
        if server.transport == "streamable_http" and cfg.runtime_mode == "hosted":
            try:
                validate_http_mcp_url(server.url or "", is_hosted=True)
            except ValueError as exc:
                logger.warning("Skipping MCP server '%s': %s", server.name, exc)
                return

        attempts = 2 if server.transport == "streamable_http" else 1
        for attempt in range(attempts):
            try:
                await mcp_manager.connect_server(server, session_factory=factory)
                logger.info("Auto-connected MCP server '%s'", server.name)
                return
            except McpConnectionError as exc:
                if "OAuth sign-in required" in str(exc):
                    logger.info(
                        "Skipping auto-connect for '%s': OAuth sign-in required",
                        server.name,
                    )
                    return
                if attempt + 1 < attempts:
                    await asyncio.sleep(_HTTP_RETRY_DELAY_SECONDS)
                    continue
                logger.warning(
                    "Auto-connect failed for MCP server '%s': %s",
                    server.name,
                    exc,
                )

    await asyncio.gather(*[_connect_one(server) for server in servers])


@asynccontextmanager
async def lifespan(app: FastAPI) -> AsyncGenerator[None, None]:
    """Manage FastAPI startup and shutdown lifecycle hooks.

    Auto-connects enabled MCP servers in the background on startup, then
    closes active MCP sessions and disposes the SQLAlchemy engine on shutdown.
    """
    cfg: Settings = getattr(app.state, "settings", None) or get_settings()
    mcp_manager: McpManager | None = getattr(app.state, "mcp_manager", None)

    auto_connect_task: asyncio.Task[None] | None = None
    if mcp_manager is not None and "pytest" not in sys.modules:
        auto_connect_task = asyncio.create_task(
            _auto_connect_mcp_servers(cfg, mcp_manager)
        )

    try:
        yield
    finally:
        if auto_connect_task is not None and not auto_connect_task.done():
            auto_connect_task.cancel()
            try:
                await auto_connect_task
            except asyncio.CancelledError:
                pass
        if mcp_manager is not None:
            await mcp_manager.close_all()
        await dispose_engine()


def create_app(settings: Settings | None = None) -> FastAPI:
    """Create and configure the FastAPI application.

    Args:
        settings: Optional settings override (used mainly in tests). Defaults
            to the cached settings loaded from environment and root ``.env``.

    Returns:
        Configured ``FastAPI`` application instance.
    """
    cfg = settings or get_settings()
    is_hosted = cfg.runtime_mode == "hosted"

    if is_hosted and "*" in cfg.cors_origin_list:
        raise ValueError("CORS_ORIGINS cannot contain '*' when RUNTIME_MODE=hosted")

    _configure_logfire(cfg)
    app = FastAPI(
        title="solace-ai API",
        version="0.1.0",
        docs_url="/docs" if not is_hosted else None,
        redoc_url="/redoc" if not is_hosted else None,
        openapi_url="/openapi.json" if not is_hosted else None,
        lifespan=lifespan,
    )
    logfire.instrument_fastapi(app, excluded_urls=r"/api/health$")
    app.state.settings = cfg
    app.state.run_registry = RunRegistry()
    app.state.approval_registry = ApprovalRegistry()
    app.state.oauth_flow_registry = OAuthFlowRegistry()
    app.state.mcp_manager = McpManager(
        default_timeout_seconds=cfg.mcp_tool_timeout_seconds,
        oauth_callback_url=cfg.oauth_callback_url,
    )

    app.add_middleware(
        CORSMiddleware,
        allow_origins=cfg.cors_origin_list,
        allow_credentials=True,
        allow_methods=(
            ["GET", "POST", "PATCH", "DELETE", "OPTIONS"] if is_hosted else ["*"]
        ),
        allow_headers=["Content-Type", "Accept"] if is_hosted else ["*"],
    )

    if is_hosted:

        @app.middleware("http")
        async def security_headers_middleware(request: Request, call_next):
            response = await call_next(request)
            response.headers.setdefault("X-Content-Type-Options", "nosniff")
            response.headers.setdefault("Referrer-Policy", "no-referrer")
            response.headers.setdefault("X-Frame-Options", "DENY")
            return response

    @app.exception_handler(Exception)
    async def unhandled_exception_handler(
        _request: Request,
        exc: Exception,
    ) -> JSONResponse:
        if cfg.runtime_mode == "hosted":
            return JSONResponse(
                status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
                content={"detail": "Internal server error"},
            )
        return JSONResponse(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            content={"detail": str(exc) or "Internal server error"},
        )

    @app.get("/api/health", response_model=HealthResponse, tags=["system"])
    async def health() -> HealthResponse:
        """Return a simple liveness check confirming the server is running."""
        return HealthResponse(status="ok")

    @app.get("/api/config", response_model=ConfigResponse, tags=["system"])
    async def config() -> ConfigResponse:
        """Return non-secret server configuration for client UI adaptation."""
        return ConfigResponse(
            runtime_mode=cfg.runtime_mode,
            provider="gemini",
            model=cfg.gemini_model,
            deep_research_provider="openrouter" if cfg.openrouter_api_key else "gemini",
            deep_research_model=(
                cfg.openrouter_model if cfg.openrouter_api_key else cfg.gemini_model
            ),
            oauth_callback_url=cfg.oauth_callback_url,
            features=cfg.public_features,
        )

    app.include_router(threads_router)
    app.include_router(runs_router)
    app.include_router(mcp_router)
    app.include_router(approvals_router)

    return app


app = create_app()
