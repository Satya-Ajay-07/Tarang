from fastapi.testclient import TestClient

from app.main import app


client = TestClient(app)


def test_root_returns_service_status():
    response = client.get("/")

    assert response.status_code == 200
    assert response.json() == {
        "status": "ok",
        "service": "Tarang API",
        "health": "/health",
    }


def test_root_accepts_head_health_probe():
    response = client.head("/")

    assert response.status_code == 200
    assert response.content == b""
