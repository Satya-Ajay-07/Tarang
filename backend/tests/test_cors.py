import pytest
from fastapi.testclient import TestClient
from starlette.middleware.cors import CORSMiddleware

from app.core.config import Settings, settings
from app.main import app, cors_origins


client = TestClient(app)


def test_configured_origins_are_used():
    cors_middleware = next(
        middleware
        for middleware in app.user_middleware
        if middleware.cls is CORSMiddleware
    )

    assert set(settings.allowed_origins_list).issubset(
        set(cors_middleware.kwargs["allow_origins"])
    )


def test_cors_test_reports_effective_origins():
    response = client.get("/cors-test")

    assert response.json()["origins"] == cors_origins


@pytest.mark.parametrize(
    "origin",
    [
        "https://tarang-git-main-satya-ajay-07s-projects.vercel.app",
        "https://tarangnetwork.vercel.app",
        "http://localhost:3000",
        "http://127.0.0.1:3000",
    ],
)
def test_preserved_cors_origins_allow_credentials(origin: str):
    response = client.get("/health", headers={"Origin": origin})

    assert response.headers["access-control-allow-origin"] == origin
    assert response.headers["access-control-allow-credentials"] == "true"


def test_unhandled_500_preserves_cors_headers_for_allowed_origin(monkeypatch):
    import redis
    from app.api.v1.endpoints import auth as auth_endpoints

    def broken_rate_limit(*args, **kwargs):
        raise redis.exceptions.ConnectionError("Connection closed by server.")

    monkeypatch.setattr(auth_endpoints, "rate_limit_auth", broken_rate_limit)
    origin = "https://tarang-git-main-satya-ajay-07s-projects.vercel.app"
    error_client = TestClient(app, raise_server_exceptions=False)

    response = error_client.post(
        "/api/v1/auth/login",
        json={"username_or_email": "user", "password": "secret"},
        headers={"Origin": origin},
    )

    assert response.status_code == 500
    assert response.json()["error"]["code"] == "INTERNAL_SERVER_ERROR"
    assert response.headers["access-control-allow-origin"] == origin
    assert response.headers["access-control-allow-credentials"] == "true"


def test_unhandled_500_does_not_allow_unconfigured_origin(monkeypatch):
    import redis
    from app.api.v1.endpoints import auth as auth_endpoints

    def broken_rate_limit(*args, **kwargs):
        raise redis.exceptions.ConnectionError("Connection closed by server.")

    monkeypatch.setattr(auth_endpoints, "rate_limit_auth", broken_rate_limit)
    error_client = TestClient(app, raise_server_exceptions=False)

    response = error_client.post(
        "/api/v1/auth/login",
        json={"username_or_email": "user", "password": "secret"},
        headers={"Origin": "https://untrusted-site.vercel.app"},
    )

    assert response.status_code == 500
    assert "access-control-allow-origin" not in response.headers


def test_vercel_preview_origin_requires_explicit_configuration():
    preview_origin = "https://preview-tarang.vercel.app"
    suffix = 0
    while preview_origin in cors_origins:
        suffix += 1
        preview_origin = f"https://preview-tarang-{suffix}.vercel.app"

    assert preview_origin not in cors_origins
    response = client.get(
        "/health",
        headers={"Origin": preview_origin},
    )

    assert "access-control-allow-origin" not in response.headers


def test_allowed_origins_reject_wildcards():
    settings = Settings(
        DATABASE_URL="postgresql://test",
        REDIS_URL="redis://test",
        SECRET_KEY="test",
        ALLOWED_ORIGINS="https://*.vercel.app",
    )

    with pytest.raises(ValueError, match="exact origins"):
        settings.allowed_origins_list
