from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel

from solace.config import RuntimeMode, Settings, get_settings


class HealthResponse(BaseModel):
    status: str


class ConfigResponse(BaseModel):
    runtime_mode: RuntimeMode
    provider: str
    model: str
    features: dict[str, bool]


def create_app(settings: Settings | None = None) -> FastAPI:
    """Create and configure the FastAPI application."""
    cfg = settings or get_settings()

    app = FastAPI(
        title="solace-ai API",
        version="0.1.0",
        docs_url="/docs" if cfg.runtime_mode == "local" else None,
        redoc_url="/redoc" if cfg.runtime_mode == "local" else None,
    )

    app.add_middleware(
        CORSMiddleware,
        allow_origins=cfg.cors_origin_list,
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
    )

    @app.get("/api/health", response_model=HealthResponse, tags=["system"])
    async def health() -> HealthResponse:
        return HealthResponse(status="ok")

    @app.get("/api/config", response_model=ConfigResponse, tags=["system"])
    async def config() -> ConfigResponse:
        return ConfigResponse(
            runtime_mode=cfg.runtime_mode,
            provider="gemini",
            model=cfg.gemini_model,
            features=cfg.public_features,
        )

    return app


app = create_app()
