from unittest.mock import MagicMock

import pytest
from fastapi.testclient import TestClient

from app import main


@pytest.fixture
def client(monkeypatch):
    monkeypatch.setattr(main.settings, "DIAGNOSTIC_SECRET", "test-diagnostic-secret")
    return TestClient(main.app)


def test_diagnostic_endpoint_requires_configured_secret(monkeypatch):
    monkeypatch.setattr(main.settings, "DIAGNOSTIC_SECRET", None)
    response = TestClient(main.app).get("/diagnostics/connectivity")

    assert response.status_code == 503
    assert response.json() == {"detail": "Diagnostics unavailable"}


def test_diagnostic_endpoint_rejects_invalid_secret(client, monkeypatch):
    engine = MagicMock()
    redis_client_factory = MagicMock()
    monkeypatch.setattr(main, "engine", engine)
    monkeypatch.setattr(main, "get_redis_client", redis_client_factory)

    response = client.get(
        "/diagnostics/connectivity",
        headers={"X-Diagnostic-Secret": "wrong-secret"},
    )

    assert response.status_code == 401
    assert response.json() == {"detail": "Unauthorized"}
    engine.connect.assert_not_called()
    redis_client_factory.assert_not_called()


def test_diagnostic_endpoint_returns_service_statuses(client, monkeypatch):
    engine = MagicMock()
    connection = engine.connect.return_value.__enter__.return_value
    connection.execute.return_value.scalar_one.return_value = 1
    redis_client = MagicMock()
    redis_client.ping.return_value = True
    monkeypatch.setattr(main, "engine", engine)
    monkeypatch.setattr(main, "get_redis_client", lambda: redis_client)

    response = client.get(
        "/diagnostics/connectivity",
        headers={"X-Diagnostic-Secret": "test-diagnostic-secret"},
    )

    assert response.status_code == 200
    assert response.json() == {"postgresql": "success", "redis": "success"}
    connection.execute.assert_called_once()
    redis_client.ping.assert_called_once()
    redis_client.close.assert_called_once()


def test_diagnostic_endpoint_hides_connection_errors(client, monkeypatch):
    engine = MagicMock()
    engine.connect.side_effect = RuntimeError("do not expose this detail")
    redis_client = MagicMock()
    redis_client.ping.side_effect = RuntimeError("do not expose this detail")
    monkeypatch.setattr(main, "engine", engine)
    monkeypatch.setattr(main, "get_redis_client", lambda: redis_client)

    response = client.get(
        "/diagnostics/connectivity",
        headers={"X-Diagnostic-Secret": "test-diagnostic-secret"},
    )

    assert response.status_code == 200
    assert response.json() == {"postgresql": "failure", "redis": "failure"}
    assert "do not expose" not in response.text
    redis_client.close.assert_called_once()
