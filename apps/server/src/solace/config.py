from functools import lru_cache
from pathlib import Path
from typing import Literal

from pydantic import field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

# Repo root is four levels above this file:
# apps/server/src/solace/config.py -> repo root
REPO_ROOT = Path(__file__).resolve().parents[4]
ROOT_ENV_FILE = REPO_ROOT / ".env"

RuntimeMode = Literal["local", "hosted"]
ThinkingLevel = Literal["minimal", "low", "medium", "high"]


class Settings(BaseSettings):
    """Application settings loaded from environment variables and root .env."""

    model_config = SettingsConfigDict(
        env_file=ROOT_ENV_FILE,
        env_file_encoding="utf-8",
        extra="ignore",
        case_sensitive=False,
    )

    runtime_mode: RuntimeMode = "local"

    gemini_api_key: str | None = None
    gemini_model: str = "gemini-3.1-flash-lite"
    gemini_thinking_level: ThinkingLevel | None = None

    openrouter_api_key: str | None = None
    openrouter_model: str = "z-ai/glm-5.3:free"

    logfire_token: str | None = None

    enable_local_mcp_stdio: bool | None = None
    mcp_tool_timeout_seconds: int = 30
    mcp_max_tool_iterations: int = 4

    server_host: str = "127.0.0.1"
    server_port: int = 8000
    api_base_url: str | None = None
    cors_origins: str = "http://localhost:5173,http://127.0.0.1:5173"

    database_url: str = "postgresql+asyncpg://solace:solace@127.0.0.1:5432/solace"
    test_database_url: str | None = None

    @field_validator("runtime_mode", mode="before")
    @classmethod
    def normalize_runtime_mode(cls, value: object) -> object:
        """Trim and lowercase ``RUNTIME_MODE`` before validating allowed values."""
        if isinstance(value, str):
            return value.strip().lower()
        return value

    @field_validator("gemini_thinking_level", mode="before")
    @classmethod
    def normalize_thinking_level(cls, value: object) -> object:
        """Trim, lowercase, and treat empty ``GEMINI_THINKING_LEVEL`` as unset."""
        if isinstance(value, str):
            normalized = value.strip().lower()
            return normalized or None
        return value

    @property
    def cors_origin_list(self) -> list[str]:
        """Parse comma-separated ``CORS_ORIGINS`` into a clean list of origins."""
        return [origin.strip() for origin in self.cors_origins.split(",") if origin.strip()]

    @property
    def local_mcp_enabled(self) -> bool:
        """Whether local ``stdio`` MCP subprocess servers are allowed.

        Defaults to ``True`` in ``local`` mode and ``False`` in ``hosted`` mode
        unless explicitly overridden via ``ENABLE_LOCAL_MCP_STDIO``.
        """
        if self.enable_local_mcp_stdio is not None:
            return self.enable_local_mcp_stdio
        return self.runtime_mode == "local"

    @field_validator("api_base_url", mode="before")
    @classmethod
    def normalize_api_base_url(cls, value: object) -> object:
        """Trim whitespace and trailing slashes; empty values become ``None``."""
        if isinstance(value, str):
            normalized = value.strip().rstrip("/")
            return normalized or None
        return value

    @property
    def oauth_callback_url(self) -> str:
        """Absolute OAuth redirect/callback URL served by the FastAPI backend."""
        base = self.api_base_url or f"http://{self.server_host}:{self.server_port}"
        return f"{base}/api/mcp/oauth/callback"

    @property
    def public_features(self) -> dict[str, bool]:
        """Non-secret capability flags advertised to web and desktop clients."""
        return {
            "mcp": True,
            "mcp_stdio": self.local_mcp_enabled,
            "mcp_http": True,
        }


@lru_cache
def get_settings() -> Settings:
    """Return the cached global ``Settings`` instance loaded from environment."""
    return Settings()
