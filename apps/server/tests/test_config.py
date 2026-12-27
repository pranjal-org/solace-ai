import pytest
from pydantic import ValidationError

from solace.config import Settings


def test_default_settings() -> None:
    settings = Settings(_env_file=None)
    assert settings.runtime_mode == "local"
    assert settings.gemini_model == "gemini-3.1-flash-lite"
    assert settings.public_features == {
        "mcp": True,
        "mcp_stdio": True,
        "mcp_http": True,
    }
    assert settings.oauth_callback_url == "http://127.0.0.1:8000/api/mcp/oauth/callback"
    assert settings.cors_origin_list == [
        "http://localhost:5173",
        "http://127.0.0.1:5173",
    ]


def test_runtime_mode_normalization() -> None:
    settings = Settings(_env_file=None, runtime_mode="  HOSTED  ")
    assert settings.runtime_mode == "hosted"


def test_invalid_runtime_mode_raises() -> None:
    with pytest.raises(ValidationError):
        Settings(_env_file=None, runtime_mode="invalid")


def test_cors_origins_parsing() -> None:
    settings = Settings(
        _env_file=None,
        cors_origins="https://app.example.com, https://admin.example.com ,",
    )
    assert settings.cors_origin_list == [
        "https://app.example.com",
        "https://admin.example.com",
    ]


def test_thinking_level_normalization() -> None:
    assert Settings(_env_file=None).gemini_thinking_level is None
    assert Settings(_env_file=None, gemini_thinking_level="   ").gemini_thinking_level is None
    assert (
        Settings(_env_file=None, gemini_thinking_level="  LOW ").gemini_thinking_level
        == "low"
    )
    with pytest.raises(ValidationError):
        Settings(_env_file=None, gemini_thinking_level="extreme")


def test_api_base_url_normalization() -> None:
    settings = Settings(_env_file=None, api_base_url="  https://api.example.com///  ")
    assert settings.api_base_url == "https://api.example.com"
    assert settings.oauth_callback_url == "https://api.example.com/api/mcp/oauth/callback"
