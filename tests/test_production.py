"""Fail-closed production defaults and access control."""

import secrets

import pytest
from cryptography.fernet import Fernet
from fastapi.testclient import TestClient
from pydantic import ValidationError

from app.config import Settings, get_settings
from app.db import recent_inspections, record_inspection
from app.main import create_app

ORIGIN = "https://workspace.example"
PASSWORD = secrets.token_urlsafe(32)


def production(**kwargs):
    values = {
        "environment": "production",
        "public_origin": ORIGIN,
        "workspace_password": PASSWORD,
        "encryption_key": Fernet.generate_key().decode(),
    }
    return Settings(_env_file=None, **{**values, **kwargs})


@pytest.mark.parametrize(
    "bad",
    [
        {"encryption_key": None},
        {"workspace_password": None},
        {"public_origin": "http://workspace.example"},
        {"public_origin": "https://*.example"},
        {"workspace_password": "tiny"},
        {"encryption_key": "bad-key"},
    ],
)
def test_required_controls(bad):
    with pytest.raises(ValidationError):
        production(**bad)


def test_production_access():
    service = create_app(production())
    with TestClient(service, base_url=ORIGIN) as client:
        for route in [
            "/",
            "/static/app.js",
            "/api/v1/settings/providers",
            "/api/v1/history",
            "/openapi.json",
        ]:
            assert client.get(route).status_code == 401
        assert client.get("/readyz").json() == {"status": "ready"}
        assert client.get("/livez").json() == {"status": "ok"}
        auth = ("nexpilot", PASSWORD)
        response = client.get("/", auth=auth)
        assert response.status_code == 200
        assert response.headers["strict-transport-security"]
        assert "no-store" in response.headers["cache-control"]
        assert "frame-ancestors 'none'" in response.headers["content-security-policy"]
        client.headers["Authorization"] = "Bearer " + PASSWORD
        assert client.get("/api/v1/settings/providers").status_code == 200
        assert client.get("/docs").status_code == 404
        assert client.get("http://workspace.example/").status_code == 403
        assert client.get("/", headers={"host": "invalid.example"}).status_code == 400
        assert (
            client.delete(
                "/api/v1/history", headers={"origin": "https://foreign.example"}
            ).status_code
            == 403
        )
        assert client.post("/api/v1/plans", content="text").status_code == 415
        assert (
            client.post("/api/v1/settings/providers/groq", json={"api_key": "a" * 4100}).status_code
            == 413
        )


def test_limits_and_history(monkeypatch):
    monkeypatch.setattr(get_settings(), "history_limit", 10)
    for n in range(12):
        record_inspection("test", str(n))
    assert len(recent_inspections(50)) == 10
    with TestClient(create_app(production(request_limit=10)), base_url=ORIGIN) as client:
        client.headers["Authorization"] = "Bearer " + PASSWORD
        for _ in range(10):
            assert client.get("/api/v1/history").status_code == 200
        result = client.get("/api/v1/history")
        assert result.status_code == 429 and result.headers["retry-after"] == "60"
        assert client.get("/livez").status_code == 200
