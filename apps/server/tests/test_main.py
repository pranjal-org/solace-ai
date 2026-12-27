import pytest
from fastapi.testclient import TestClient

from solace.config import Settings
from solace.main import create_app


def test_health_endpoint() -> None:
    app = create_app(Settings(_env_file=None))
    client = TestClient(app)

    response = client.get("/api/health")
    assert response.status_code == 200
    assert response.json() == {"status": "ok"}


def test_config_endpoint_excludes_secrets() -> None:
    app = create_app(
        Settings(
            _env_file=None,
            runtime_mode="local",
            gemini_api_key="super-secret-key",
            gemini_model="gemini-3.1-flash-lite",
        )
    )
    client = TestClient(app)

    response = client.get("/api/config")
    assert response.status_code == 200

    body = response.json()
    assert body == {
        "runtime_mode": "local",
        "provider": "gemini",
        "model": "gemini-3.1-flash-lite",
        "oauth_callback_url": "http://127.0.0.1:8000/api/mcp/oauth/callback",
        "features": {
            "mcp": True,
            "mcp_stdio": True,
            "mcp_http": True,
        },
    }
    assert "super-secret-key" not in response.text
    assert "api_key" not in response.text.lower()


def test_hosted_mode_disables_docs_and_reports_mode() -> None:
    app = create_app(Settings(_env_file=None, runtime_mode="hosted"))
    client = TestClient(app)

    config_response = client.get("/api/config")
    assert config_response.status_code == 200
    assert config_response.json()["runtime_mode"] == "hosted"
    assert config_response.json()["features"] == {
        "mcp": True,
        "mcp_stdio": False,
        "mcp_http": True,
    }
    assert config_response.headers["x-content-type-options"] == "nosniff"
    assert config_response.headers["referrer-policy"] == "no-referrer"
    assert config_response.headers["x-frame-options"] == "DENY"

    assert client.get("/docs").status_code == 404
    assert client.get("/redoc").status_code == 404
    assert client.get("/openapi.json").status_code == 404


def test_local_mode_exposes_openapi_schema() -> None:
    app = create_app(Settings(_env_file=None, runtime_mode="local"))
    client = TestClient(app)

    assert client.get("/openapi.json").status_code == 200


def test_hosted_mode_rejects_wildcard_cors_origin() -> None:
    with pytest.raises(ValueError, match="CORS_ORIGINS"):
        create_app(
            Settings(_env_file=None, runtime_mode="hosted", cors_origins="*")
        )
