import os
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
from solace.db.session import dispose_engine, get_engine
from solace.services.approvals import ApprovalRegistry
from solace.services.mcp_manager import McpManager
from solace.services.mcp_oauth import OAuthFlowRegistry
from solace.services.runs import RunRegistry

_logfire_configured = False


def _configure_logfire(cfg: Settings) -> None:
    """Configure Logfire and global OpenTelemetry instrumentors once per process."""
    global _logfire_configured
    if _logfire_configured:
        return
    if cfg.logfire_token:
        os.environ.setdefault(
            "OTEL_INSTRUMENTATION_GENAI_CAPTURE_MESSAGE_CONTENT",
            "SPAN_ONLY",
        )
    logfire.configure(
        token=cfg.logfire_token,
        service_name="solace-ai",
        environment=cfg.runtime_mode,
        send_to_logfire=False if "pytest" in sys.modules else "if-token-present",
        console=False,
    )
    logfire.instrument_google_genai()
    _logfire_configured = True


class HealthResponse(BaseModel):
    """Response body for the liveness health check endpoint."""

    status: str


class ConfigResponse(BaseModel):
    """Non-secret runtime metadata returned to web and desktop clients."""

    runtime_mode: RuntimeMode
    provider: str
    model: str
    oauth_callback_url: str
    features: dict[str, bool]


@asynccontextmanager
async def lifespan(app: FastAPI) -> AsyncGenerator[None, None]:
    """Manage FastAPI startup and shutdown lifecycle hooks.

    Closes active MCP subprocess sessions and disposes the global SQLAlchemy
    engine on shutdown so resources release cleanly.
    """
    logfire.instrument_sqlalchemy(engine=get_engine())
    yield
    mcp_manager: McpManager | None = getattr(app.state, "mcp_manager", None)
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
            oauth_callback_url=cfg.oauth_callback_url,
            features=cfg.public_features,
        )

    app.include_router(threads_router)
    app.include_router(runs_router)
    app.include_router(mcp_router)
    app.include_router(approvals_router)

    return app


app = create_app()
