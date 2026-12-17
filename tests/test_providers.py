"""Exercise full API contracts using isolated credentials and stubbed provider networks."""

import json
import secrets

import httpx
import pytest
from cryptography.fernet import Fernet
from fastapi.testclient import TestClient

from app.config import get_settings
from app.db import Credential, SessionLocal
from app.main import create_app
from app.providers import PROVIDERS
from app.repository import assemble

ROOT = "/api/v1/settings/providers"
HOSTS = {
    "gemini": "generativelanguage.googleapis.com",
    "groq": "api.groq.com",
    "cloudflare": "api.cloudflare.com",
    "nvidia": "integrate.api.nvidia.com",
    "zai": "api.z.ai",
    "openrouter": "openrouter.ai",
}


def network(monkeypatch, respond):
    client = httpx.AsyncClient
    monkeypatch.setattr(
        httpx, "AsyncClient", lambda **kw: client(transport=httpx.MockTransport(respond), **kw)
    )


def success(data):
    return httpx.Response(200, json={"choices": [{"message": {"content": json.dumps(data)}}]})


@pytest.mark.parametrize("provider", HOSTS)
def test_key_lifecycle_and_routing(monkeypatch, provider):
    path = ROOT + "/" + provider
    key = secrets.token_urlsafe(32)
    details = {"api_key": key}
    if provider == "cloudflare":
        details["account_id"] = "a" * 32
    calls = []

    def respond(request):
        calls.append(request)
        assert request.url.host == HOSTS[provider]
        assert request.url.scheme == "https"
        assert request.url.path.endswith("/chat/completions")
        assert request.headers["authorization"] == "Bearer " + key
        if provider == "cloudflare":
            assert "/accounts/" + "a" * 32 + "/ai/" in request.url.path
        payload = json.loads(request.content)
        assert payload["model"] == PROVIDERS[provider].model
        assert key not in json.dumps(payload)
        if len(calls) == 1:
            assert payload["messages"][1]["content"] == "{}"
            return success({"status": "ok"})
        return success({"answer": "The sample uses SQLite.", "citations": [1]})

    network(monkeypatch, respond)
    with TestClient(create_app(get_settings())) as client:
        assert client.post(path + "/test", json=details).json() == {"status": "ok"}
        assert all(item["source"] == "none" for item in client.get(ROOT).json())
        assert client.post(path, json=details).status_code == 204
        assert len(calls) == 1
        with SessionLocal() as db:
            encrypted = db.get(Credential, provider).ciphertext
            assert key.encode() not in encrypted
            assert (
                key
                in Fernet(get_settings().encryption_key.get_secret_value())
                .decrypt(encrypted)
                .decode()
            )
        response = client.get(ROOT)
        assert key not in response.text
        assert next(p for p in response.json() if p["id"] == provider)["source"] == "saved"
        sample = assemble("sample", "a" * 40, ["README.md"], {"README.md": "SQLite is used."})
        data = {
            "snapshot_id": sample.report.snapshot_id,
            "provider": provider,
            "question": "SQLite?",
        }
        assert client.post("/api/v1/ask", json=data).json()["generated_by"] == "local"
        assert len(calls) == 1
        data["use_model"] = True
        assert client.post("/api/v1/ask", json=data).json()["generated_by"] == provider
        assert len(calls) == 2
        assert key not in client.get("/api/v1/history").text
        assert client.delete(path).status_code == 204
        assert (
            client.post(
                path + "/test", json=None, headers={"content-type": "application/json"}
            ).status_code
            == 422
        )
        assert len(calls) == 2


def test_key_is_never_echoed_or_forwarded_to_arbitrary_urls(monkeypatch):
    canary = secrets.token_urlsafe()

    def reject(request):
        return httpx.Response(401, text=canary)

    network(monkeypatch, reject)
    with TestClient(create_app(get_settings())) as client:
        for payload in [
            {"api_key": [canary]},
            {"api_key": canary, "url": "https://invalid.example"},
            {"api_key": canary + "\n"},
            {"api_key": canary, "account_id": "../../"},
        ]:
            result = client.post(ROOT + "/groq", json=payload)
            assert result.status_code == 422
            assert canary not in result.text
        result = client.post(ROOT + "/cloudflare", json={"api_key": canary, "account_id": "../"})
        assert result.status_code == 422
        data = {"api_key": canary}
        assert client.post(ROOT + "/unknown", json=data).status_code == 422
        assert client.post(ROOT + "/groq", json=data).status_code == 204
        result = client.post(
            ROOT + "/groq/test", content="null", headers={"content-type": "application/json"}
        )
        assert result.status_code == 422 and canary not in result.text
        assert client.get("/api/v1/history").json() == []


def test_model_plans_and_changes_with_fallback_disabled(monkeypatch):
    monkeypatch.setattr(get_settings(), "ai_fallback_order", "off")
    calls = []

    def respond(request):
        calls.append(request.url.host)
        if len(calls) == 1:
            return success(
                {
                    "title": "Example",
                    "summary": "Update",
                    "steps": [
                        {"category": "implement", "title": "Change", "details": "Edit"},
                        {"category": "test", "title": "Test", "details": "Check"},
                    ],
                    "risks": ["Risk"],
                    "acceptance_criteria": ["Check"],
                }
            )
        if len(calls) == 2:
            return success({"original": "Before", "replacement": "After"})
        return httpx.Response(429)

    network(monkeypatch, respond)
    with TestClient(create_app(get_settings())) as client:
        for item in ["gemini", "groq"]:
            assert (
                client.post(
                    ROOT + "/" + item, json={"api_key": secrets.token_urlsafe()}
                ).status_code
                == 204
            )
        payload = {"task": "Upgrade the planner", "use_model": True, "provider": "gemini"}
        assert client.post("/api/v1/plans", json=payload).json()["generated_by"] == "gemini"
        snap = assemble("example", "a" * 40, ["README.md"], {"README.md": "Before\n"})
        change = {
            "snapshot_id": snap.report.snapshot_id,
            "provider": "gemini",
            "path": "README.md",
            "instruction": "Replace the word",
        }
        assert client.post("/api/v1/proposals", json=change).json()["content"] == "After\n"
        assert client.post("/api/v1/plans", json=payload).json()["generated_by"] == "deterministic"
        assert calls == [HOSTS["gemini"]] * 3


def test_local_key_survives_restart_and_tamper_fails(monkeypatch, tmp_path):
    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr(get_settings(), "encryption_key", None)
    key = secrets.token_urlsafe()
    with TestClient(create_app(get_settings())) as client:
        assert client.post(ROOT + "/groq", json={"api_key": key}).status_code == 204
    assert (tmp_path / "data" / "provider.key").is_file()
    with TestClient(create_app(get_settings())) as client:
        assert client.get("/api/v1/health").json()["model_configured"]
        (tmp_path / "data" / "provider.key").write_bytes(Fernet.generate_key())
        response = client.post(
            ROOT + "/groq/test", content="null", headers={"content-type": "application/json"}
        )
        assert response.status_code == 503 and key not in response.text


def test_groq_schema_uses_only_model_generated_fields():
    from app.models import EngineeringPlan
    from app.providers import Verification, groq_response_format

    plan = groq_response_format(EngineeringPlan)["json_schema"]["schema"]
    assert set(plan["required"]) == {
        "title",
        "summary",
        "assumptions",
        "steps",
        "risks",
        "acceptance_criteria",
    }
    step = plan["properties"]["steps"]["items"]
    assert set(step["required"]) == {"category", "title", "details"}
    assert "test" in step["properties"]["category"]["enum"]
    assert step["additionalProperties"] is False
    probe = groq_response_format(Verification)["json_schema"]["schema"]
    assert probe["properties"]["status"]["enum"] == ["ok"]
