"""Exercise routing without sending source or credentials to external services."""

import asyncio
import json
import secrets
import time

import httpx
import pytest
from fastapi.testclient import TestClient
from pydantic import SecretStr

from app.config import Settings, get_settings
from app.main import create_app
from app.providers import PROVIDERS, ProviderRoute, Verification, provider_info
from app.repository import SourceError

ORDER = ("groq", "gemini", "zai", "nvidia", "cloudflare")
API = "/api/v1/"


@pytest.fixture
def keys(monkeypatch, tmp_path):
    values = {name: secrets.token_urlsafe(32) for name in ORDER}
    env = tmp_path / ".env"
    env.write_text(
        "".join(f"{p.upper()}_API_KEY={key}\n" for p, key in values.items())
        + "CLOUDFLARE_ACCOUNT_ID="
        + "a" * 32
        + "\n"
    )
    config = Settings(_env_file=env)
    current = get_settings()
    for field in [*(name + "_api_key" for name in values), "cloudflare_account_id"]:
        monkeypatch.setattr(current, field, getattr(config, field))
    assert not any(v in repr(current) for v in values.values())
    assert {p.id for p in provider_info() if p.source == "environment"} == set(ORDER)
    return values


def install_transport(monkeypatch, keys, respond):
    def authenticated(request):
        name = next(
            name for name in ORDER if request.url.host == httpx.URL(PROVIDERS[name].url).host
        )
        assert request.url.scheme == "https"
        assert request.headers["authorization"] == "Bearer " + keys[name]
        if name == "cloudflare":
            assert "/accounts/" + "a" * 32 + "/ai/v1/" in request.url.path
        assert not any(k in request.content.decode() for k in keys.values())
        payload = json.loads(request.content)
        assert payload["model"] == PROVIDERS[name].model
        return respond(name, json.loads(payload["messages"][1]["content"]))

    client = httpx.AsyncClient
    monkeypatch.setattr(
        httpx,
        "AsyncClient",
        lambda **kw: client(transport=httpx.MockTransport(authenticated), **kw),
    )


def reply(data):
    return httpx.Response(200, json={"choices": [{"message": {"content": json.dumps(data)}}]})


def test_key_cooldown_preserves_request_and_recovers(monkeypatch, keys):
    calls = []
    payload = {"question": "What is in the README?"}

    def respond(name, data):
        assert data == payload
        calls.append(name)
        if len(calls) == 1:
            return httpx.Response(429, headers={"Retry-After": "120"})
        return reply({"status": "ok"})

    install_transport(monkeypatch, keys, respond)
    for _ in range(2):
        asyncio.run(ProviderRoute("groq").run("Context", payload, Verification))
    assert calls == ["groq", "gemini", "gemini"]
    # An updated credential must not inherit a previous credential's cooldown.
    keys["groq"] = secrets.token_urlsafe(32)
    monkeypatch.setattr(get_settings(), "groq_api_key", SecretStr(keys["groq"]))
    asyncio.run(ProviderRoute("groq").run("Context", payload, Verification))
    assert calls[-1] == "groq"


def test_job_survives_four_provider_failures_and_keeps_context(monkeypatch, keys):
    calls = []

    def respond(name, data):
        calls.append((name, data))
        if len(calls) == 1:
            return reply({"action": "read", "paths": ["sum.py"]})
        if len(calls) == 2:
            return reply(
                {
                    "action": "edit",
                    "edits": [{"path": "sum.py", "original": "a-b", "replacement": "a+("}],
                }
            )
        if name == "groq":
            return httpx.Response(429)
        if name == "gemini":
            raise httpx.ReadTimeout("test")
        if name == "zai":
            return httpx.Response(503)
        if name == "nvidia":
            return reply({"action": "edit", "edits": []})
        if len(calls) == 7:
            return reply({"action": "read", "paths": ["test_sum.py"]})
        return reply(
            {
                "action": "edit",
                "edits": [{"path": "sum.py", "original": "a-b", "replacement": "a+b"}],
            }
        )

    install_transport(monkeypatch, keys, respond)
    files = {
        "sum.py": "def total(a,b):\n    return a-b\n",
        "test_sum.py": "from sum import total\n",
    }
    with TestClient(create_app(get_settings())) as c:
        snap = c.post(API + "repositories/folder", json={"name": "ledger", "files": files}).json()
        task = {
            "task": "Fix the incorrect addition",
            "snapshot_id": snap["snapshot_id"],
            "tool": "agent",
            "provider": "groq",
        }
        run = c.post(API + "jobs", json=task).json()
        for _ in range(200):
            run = c.get(API + "jobs/" + run["id"]).json()
            if run["status"] != "running":
                break
            time.sleep(0.01)
        assert run["status"] == "review", run["events"]
        assert run["changes"][0]["content"] == files["sum.py"].replace("a-b", "a+b")
        assert sum("backup" in event for event in run["events"]) == 4
        assert [n for n, _ in calls] == ["groq", "groq", *ORDER, "cloudflare"]
        context = calls[2][1]
        assert context["task"] == task["task"]
        assert "Invalid syntax" in context["validation"]
        assert context["source"] == {"sum.py": files["sum.py"]}
        assert [step["action"] for step in context["steps"]] == ["read", "edit"]
        assert all(data == context for _, data in calls[3:7])
        assert calls[-1][1]["source"] == files
        assert not any(k in json.dumps(run) for k in keys.values())


def test_answer_attributes_backup_and_preserves_evidence(monkeypatch, keys):
    calls = []

    def respond(name, data):
        calls.append((name, data))
        if name == "nvidia":
            return reply({"answer": "Invalid citation", "citations": [404]})
        return reply({"answer": "Use pytest", "citations": [1]})

    install_transport(monkeypatch, keys, respond)
    with TestClient(create_app(get_settings())) as c:
        snap = c.post(
            API + "repositories/folder", json={"name": "app", "files": {"README.md": "Use pytest."}}
        ).json()
        result = c.post(
            API + "ask",
            json={
                "snapshot_id": snap["snapshot_id"],
                "provider": "nvidia",
                "use_model": True,
                "question": "How to run pytest?",
            },
        ).json()
        assert result["generated_by"] == "groq"
        assert [n for n, _ in calls] == ["nvidia", "groq"]
        assert calls[0][1] == calls[1][1]


def test_no_key_crossover_or_retries_for_connection_tests(monkeypatch, keys):
    calls = []

    def reject(name, data):
        calls.append(name)
        return httpx.Response(401)

    install_transport(monkeypatch, keys, reject)
    passwd = secrets.token_urlsafe(32)
    admin = ("nexpilot", passwd)
    with TestClient(create_app(Settings(workspace_password=passwd))) as c:
        member = c.post(API + "members", auth=admin, json={"name": "Tester"}).json()
        auth = ("nexpilot", member["key"])
        rows = c.get(API + "settings/providers", auth=auth).json()
        assert all(p["source"] == "none" for p in rows)
        payload = {"provider": "groq", "use_model": True, "task": "Write an API"}
        assert (
            c.post(API + "plans", auth=auth, json=payload).json()["generated_by"] == "deterministic"
        )
        assert not calls
        probe = c.post(
            API + "settings/providers/groq/test",
            auth=admin,
            headers={"Content-Type": "application/json"},
        )
        assert probe.status_code == 422 and calls == ["groq"]


def test_route_order_cancellation_and_input_guards(monkeypatch, keys):
    monkeypatch.setattr(get_settings(), "ai_fallback_order", "cloudflare,groq,zai,groq")
    route = ProviderRoute("zai")
    assert route.order == ["zai", "cloudflare", "groq"]
    with pytest.raises(SourceError, match="sensitive"):
        asyncio.run(route.run("Test", {"task": "api_key=" + "x" * 32}, Verification))
    assert route.current == "zai"

    async def cancelled(*args):
        raise asyncio.CancelledError

    monkeypatch.setattr("app.providers.generate", cancelled)
    with pytest.raises(asyncio.CancelledError):
        asyncio.run(route.run("Test", {}, Verification))
    assert route.current == "zai"


def test_all_unavailable_falls_back_locally_without_repeating(monkeypatch, keys):
    calls = []

    def respond(name, data):
        calls.append(name)
        return httpx.Response(403)

    install_transport(monkeypatch, keys, respond)
    with TestClient(create_app(get_settings())) as c:
        payload = {"provider": "gemini", "use_model": True, "task": "Write new tests"}
        response = c.post(API + "plans", json=payload).json()
        assert response["generated_by"] == "deterministic" and response["warning"]
        assert calls == ["gemini", "groq", "zai", "nvidia", "cloudflare"]


def test_conversation_survives_switch_and_rejects_cross_snapshot(monkeypatch, keys):
    seen = []

    def respond(name, data):
        seen.append((name, data))
        if name == "groq":
            return reply({"answer": "Discard this", "citations": [999]})
        return reply({"answer": "Use pytest", "citations": [1]})

    install_transport(monkeypatch, keys, respond)
    with TestClient(create_app(get_settings())) as client:

        def project():
            return client.post(
                API + "repositories/folder",
                json={"name": "app", "files": {"README.md": "Use pytest."}},
            ).json()["snapshot_id"]

        first = project()
        body = dict(
            snapshot_id=first,
            provider="zai",
            use_model=True,
            question="How to run pytest?",
            remember=True,
        )
        chat = client.post(API + "ask", json=body).json()["conversation_id"]
        body.update(conversation_id=chat, provider="groq", question="How do I use it?")
        second = client.post(API + "ask", json=body).json()
        assert second["conversation_id"] == chat
        assert seen[-1][1] == seen[-2][1]
        assert seen[-1][1]["history"] == [
            {"question": "How to run pytest?", "answer": "Use pytest"}
        ]
        for changed in [{"snapshot_id": project()}, {"use_model": False}]:
            assert client.post(API + "ask", json=body | changed).status_code == 409
        assert (
            client.post(
                API + f"repositories/{first}/forget", json={"conversation_id": chat}
            ).status_code
            == 204
        )
        assert client.post(API + "ask", json=body).status_code == 409
