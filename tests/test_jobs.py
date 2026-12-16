"""Task execution, workspace boundaries and external writes with simulated remote APIs."""

import json
import secrets
import time
from datetime import UTC, datetime

import httpx
import pytest
import yaml
from fastapi.testclient import TestClient

from app.config import Settings, get_settings
from app.main import create_app
from app.models import WorkflowRun
from app.repository import assemble

V = "/api/v1"
JOBS = V + "/jobs"
FOLDER = V + "/repositories/folder"
PROJECT = {
    "name": "invoices",
    "files": {
        "main.py": "def total(a,b):\n    return a-b\n",
        "tests/test_total.py": "from main import total\n",
        "requirements.txt": "pytest\n",
        ".env": "not uploaded",
        "../config.py": "hidden",
        ".git/config": "not uploaded",
        "unsafe.py": "api_key = '" + "x" * 24 + "'",
    },
}


@pytest.fixture
def client():
    with TestClient(create_app(get_settings())) as session:
        yield session


def run(client, key, tool="verify", prompt="Fix the total calculation", **extra):
    response = client.post(
        JOBS,
        json={
            "task": prompt,
            "snapshot_id": key,
            "tool": tool,
            "provider": "groq" if tool == "agent" else None,
        },
        **extra,
    )
    assert response.status_code == 202, response.text
    endpoint = JOBS + "/" + response.json()["id"]
    for _ in range(150):
        job = client.get(endpoint, **extra).json()
        if job["status"] != "running":
            return job
        time.sleep(0.01)
    pytest.fail("Job did not complete")


def network(monkeypatch, handler):
    original = httpx.AsyncClient
    monkeypatch.setattr(
        httpx, "AsyncClient", lambda **kw: original(transport=httpx.MockTransport(handler), **kw)
    )


def test_folder_tools(client):
    report = client.post(FOLDER, json=PROJECT).json()
    assert set(report["indexed_files"]) == {"main.py", "tests/test_total.py", "requirements.txt"}
    key = report["snapshot_id"]
    ci = run(client, key, "ci")
    assert ci["status"] == "review"
    file = ci["changes"][0]
    assert file["path"] == ".github/workflows/project-checks.yml"
    assert file["patch"].startswith("--- /dev/null\n+++ b/")
    parsed = yaml.safe_load(file["content"])
    assert parsed["jobs"]["verify"]["steps"][-1]["run"] == "python -m pytest -q"
    assert parsed["permissions"] == {"contents": "read"}
    docker = run(client, key, "docker")
    assert {c["path"] for c in docker["changes"]} == {"Dockerfile", ".dockerignore"}
    assert "USER 10001" in docker["changes"][0]["content"]
    assert run(client, key)["status"] == "checked"
    assert (
        client.post(
            JOBS + "/" + ci["id"] + "/publish", json={"digest": ci["digest"], "confirm": True}
        ).status_code
        == 409
    )
    bad = client.post(FOLDER, json={"name": "broken", "files": {"a.py": "def ("}}).json()
    failed = run(client, bad["snapshot_id"])
    assert failed["status"] == "failed" and "a.py" in failed["checks"][0]
    assert (
        client.post(FOLDER, json={"name": "nothing", "files": {".env": "abc"}}).status_code == 422
    )


def test_node_lockfile_metadata(client):
    data = {
        "name": "shop",
        "files": {
            "package.json": json.dumps({"scripts": {"test": "vitest", "start": "node index.js"}})
        },
        "has_npm_lock": True,
    }
    key = client.post(FOLDER, json=data).json()["snapshot_id"]
    assert "npm run test" in run(client, key, "ci")["changes"][0]["content"]
    assert "USER node" in run(client, key, "docker")["changes"][0]["content"]


def test_model_reads_repairs_and_adds_regression_test(client, monkeypatch):
    trace = []
    keyval = secrets.token_urlsafe(32)

    def respond(request):
        assert request.url.host == "api.groq.com"
        assert request.headers["authorization"] == "Bearer " + keyval
        payload = json.loads(request.content)
        response_format = payload["response_format"]
        assert response_format["type"] == "json_schema"
        assert response_format["json_schema"]["strict"]
        schema = response_format["json_schema"]["schema"]
        assert schema["additionalProperties"] is False
        assert set(schema["required"]) == {"action", "paths", "edits"}
        update = schema["properties"]["edits"]["items"]
        assert update["additionalProperties"] is False
        assert set(update["required"]) == {"path", "original", "replacement"}
        trace.append(json.loads(payload["messages"][1]["content"]))
        edit = {"path": "main.py", "original": "return a-b", "replacement": "return a+b"}
        if len(trace) <= 2:
            decision = {"action": "read", "paths": ["main.py"], "edits": []}
        elif len(trace) == 3:
            decision = {
                "action": "edit",
                "paths": [],
                "edits": [dict(edit, replacement="return a+(")],
            }
        else:
            decision = {
                "action": "edit",
                "edits": [
                    edit,
                    {
                        "path": "tests/test_sum.py",
                        "original": "",
                        "replacement": (
                            "from main import total\n\ndef test_sum():\n    assert total(2,3)==5\n"
                        ),
                    },
                ],
            }
        return httpx.Response(
            200, json={"choices": [{"message": {"content": json.dumps(decision)}}]}
        )

    network(monkeypatch, respond)
    assert client.post(V + "/settings/providers/groq", json={"api_key": keyval}).status_code == 204
    key = client.post(FOLDER, json=PROJECT).json()["snapshot_id"]
    job = run(client, key, "agent")
    assert job["status"] == "review", job["events"]
    assert len(trace) == 4
    assert "Submit the edit action" in trace[2]["validation"]
    assert sum(item.startswith("Read main.py") for item in job["events"]) == 1
    assert not trace[0]["source"] and "unsafe.py" not in trace[0]["files"]
    assert trace[1]["source"] == {"main.py": PROJECT["files"]["main.py"]}
    assert "Invalid syntax" in trace[-1]["validation"]
    assert len(job["changes"]) == 2 and "return a+b" in job["changes"][0]["content"]
    assert len(job["digest"]) == 64
    assert (
        client.get(V + "/repositories/" + key + "/source?path=main.py").json()["content"]
        == PROJECT["files"]["main.py"]
    )
    assert "changes" not in client.get(JOBS).json()[0]


def test_reject_unread_and_unsafe_changes(client):
    from app import jobs
    from app.repository import SourceError, snapshot

    key = client.post(FOLDER, json=PROJECT).json()["snapshot_id"]
    snap = snapshot(key)
    for path in ("main.py", "../run.py", ".env", ".git/hooks/run.py", "Main.py"):
        update = jobs.Update(path=path, original="", replacement="print('ignored')")
        with pytest.raises(SourceError):
            jobs.stage(snap, None, [update], set())


def test_github_writes_need_review_and_stable_base(client, monkeypatch):
    key = secrets.token_urlsafe(30)
    sha = "b" * 40
    default = ["c" * 40]
    writes = []

    def github(request):
        path = request.url.path.removeprefix("/repos/team/project")
        assert request.headers["authorization"] == "Bearer " + key
        if request.method == "POST":
            writes.append((path, json.loads(request.content)))
        if path == "/user":
            data = {"login": "dev"}
        elif path == "/git/ref/heads/main":
            data = {"object": {"sha": default[0]}}
        elif path == "/git/commits/" + sha:
            data = {"tree": {"sha": "d" * 40}}
        elif path == "/git/trees":
            data = {"sha": "e" * 40}
        elif path == "/git/commits":
            data = {"sha": "f" * 40}
        elif path == "/git/refs":
            data = {}
        elif path.startswith("/git/ref/heads/nexpilot/task-"):
            data = {"object": {"sha": "f" * 40}}
        elif path == "/pulls":
            data = {"number": 22}
        elif path == "/actions/runs":
            assert request.url.params["head_sha"] == "f" * 40
            data = {
                "workflow_runs": [
                    {
                        "id": 98,
                        "head_sha": "f" * 40,
                        "name": "Tests",
                        "status": "completed",
                        "conclusion": "success",
                    }
                ]
            }
        elif path == "/actions/runs/12":
            data = {"status": "completed", "conclusion": "failure", "head_sha": sha}
        elif path == "/actions/runs/12/rerun-failed-jobs":
            return httpx.Response(202)
        else:
            raise AssertionError(path)
        return httpx.Response(200, json=data)

    network(monkeypatch, github)
    link = "https://github.com/team/project"
    workflow = WorkflowRun(
        name="CI",
        number=4,
        commit=sha[:7],
        url=link + "/actions/runs/12",
        created_at=datetime.now(UTC),
        status="failure",
    )
    snap = assemble(
        "team/project",
        sha,
        ["main.py"],
        {"main.py": "print('ready')\n"},
        url=link,
        metadata={"default_branch": "main", "private": True},
        authenticated=True,
        runs=[workflow],
    )
    settings = V + "/settings/github"
    assert client.post(settings, json={"token": key}).json() == {"connected": True}
    assert key not in client.get(settings).text
    sid = snap.report.snapshot_id
    job = run(client, sid, "ci")
    publish = JOBS + "/" + job["id"] + "/publish"
    approved = {"confirm": True, "digest": job["digest"]}
    for bad in [dict(approved, confirm=False), dict(approved, digest="0" * 64), approved]:
        assert client.post(publish, json=bad).status_code == 409
    assert writes == []
    default[0] = sha
    result = client.post(publish, json=approved).json()
    assert result["pull_request"] == link + "/pull/22"
    assert [path for path, _ in writes] == ["/git/trees", "/git/commits", "/git/refs", "/pulls"]
    assert writes[0][1]["tree"][0]["content"] == job["changes"][0]["content"]
    assert writes[1][1]["parents"] == [sha]
    assert writes[2][1]["ref"].startswith("refs/heads/nexpilot/task-")
    assert writes[3][1]["draft"] and writes[3][1]["base"] == "main"
    assert client.post(publish, json=approved).status_code == 409
    checks = client.get(JOBS + "/" + job["id"] + "/ci").json()
    assert checks == [{"name": "Tests", "status": "success", "url": link + "/actions/runs/98"}]
    retry = V + "/ci/retry"
    params = {"snapshot_id": sid, "run_id": 12, "confirm": True}
    assert client.post(retry, json=dict(params, confirm=False)).status_code == 422
    assert client.post(retry, json=params).json()["status"] == "queued"
    assert client.post(retry, json=params).status_code == 422
    assert writes[-1][0] == "/actions/runs/12/rerun-failed-jobs"
    assert client.delete(settings).status_code == 204
    assert not client.get(settings).json()["connected"]


def test_operator_and_two_independent_users():
    admin = secrets.token_urlsafe(32)
    settings = Settings(workspace_password=admin, admin_default_provider="groq")
    with TestClient(create_app(settings)) as client:
        people = V + "/members"

        def create(name):
            return client.post(people, auth=("nexpilot", admin), json={"name": name}).json()

        a, b = create("Alex"), create("Sam")
        alice = {"headers": {"Authorization": "Bearer " + a["key"]}}
        sam = {"auth": ("nexpilot", b["key"])}
        profile = V + "/workspace"
        operator = client.get(profile, auth=("nexpilot", admin)).json()
        assert operator["default_provider"] == "groq"
        assert client.get(profile, **alice).json()["default_provider"] is None
        assert client.get(people, **alice).status_code == 403
        assert client.get(people, **sam).status_code == 403
        key = client.post(FOLDER, json=PROJECT, **alice).json()["snapshot_id"]
        job = run(client, key, "ci", **alice)
        assert client.get(V + "/repositories/" + key, **sam).status_code == 404
        assert client.get(JOBS + "/" + job["id"], **sam).status_code == 404
        assert client.get(JOBS, **sam).json() == []
        assert client.get(V + "/history", **sam).json() == []
        assert client.get(V + "/history", **alice).json()
        providers = V + "/settings/providers"
        assert (
            client.post(
                providers + "/groq", json={"api_key": secrets.token_urlsafe(24)}, **alice
            ).status_code
            == 204
        )
        assert all(item["source"] == "none" for item in client.get(providers, **sam).json())
        assert client.delete(people + "/" + a["id"], auth=("nexpilot", admin)).status_code == 204
        assert client.get(JOBS, **alice).status_code == 401
        assert client.get(JOBS, **sam).status_code == 200


def test_cancel_waiting_agent(client, monkeypatch):
    import asyncio

    from app import jobs

    async def wait_for_response(*args):
        await asyncio.sleep(25)

    monkeypatch.setattr(jobs, "generate", wait_for_response)
    sid = client.post(FOLDER, json=PROJECT).json()["snapshot_id"]
    job = client.post(
        JOBS, json={"snapshot_id": sid, "task": "Write unit tests", "provider": "groq"}
    ).json()
    endpoint = JOBS + "/" + job["id"]
    assert client.post(endpoint + "/cancel", json={}).json()["status"] == "cancelled"
    assert client.get(endpoint).json()["changes"] == []


def test_agent_requires_credentials_and_rejects_sensitive_tasks(client):
    sid = client.post(FOLDER, json=PROJECT).json()["snapshot_id"]
    assert (
        client.post(JOBS, json={"snapshot_id": sid, "task": "Fix income totals"}).status_code == 422
    )
    assert (
        client.post(
            JOBS, json={"snapshot_id": sid, "task": "Store api_key=" + "z" * 24, "provider": "groq"}
        ).status_code
        == 422
    )
    job = run(client, sid, "agent")
    assert job["status"] == "failed"
    assert "Settings" in job["events"][-1]
    assert not job["changes"]


def test_private_access_is_explicit_and_pinned(client, monkeypatch):
    keyval = secrets.token_urlsafe(32)
    sha = "d" * 40

    def respond(request):
        path = request.url.path.removeprefix("/repos/team/app")
        assert request.url.host == "api.github.com"
        if path == "" and "authorization" not in request.headers:
            return httpx.Response(404)
        assert request.headers["authorization"] == "Bearer " + keyval
        if path == "/user":
            return httpx.Response(200, json={"login": "builder"})
        if path == "":
            data = {"private": True, "visibility": "private", "default_branch": "main"}
        elif path == "/commits":
            data = [{"sha": sha}]
        elif path == "/git/trees/" + sha:
            data = {
                "tree": [
                    {"path": "src.py", "type": "blob", "mode": "100644", "size": 11},
                    {"path": "link.py", "type": "blob", "mode": "120000", "size": 4},
                ]
            }
        elif path == "/actions/runs":
            data = {"workflow_runs": []}
        elif path == "/contents/src.py":
            assert request.url.params["ref"] == sha
            return httpx.Response(200, text="value = 42\n")
        else:
            raise AssertionError(path)
        return httpx.Response(200, json=data)

    network(monkeypatch, respond)
    route = V + "/repositories/inspect"
    data = {"repository_url": "https://github.com/team/app"}
    assert client.post(route, json=dict(data, authenticated=True)).status_code == 409
    assert client.post(V + "/settings/github", json={"token": keyval}).status_code == 200
    assert client.post(route, json=data).status_code == 404
    report = client.post(route, json=dict(data, authenticated=True)).json()
    assert report["private"] and report["authenticated"] and report["revision"] == sha
    assert report["indexed_files"] == ["src.py"]
    assert keyval not in json.dumps(report)


def test_edit_paths_are_not_read_permissions(client):
    from pydantic import ValidationError

    from app.jobs import Decision, stage
    from app.repository import SourceError, snapshot

    snap = snapshot(client.post(FOLDER, json=PROJECT).json()["snapshot_id"])
    edit = {"path": "main.py", "original": "a-b", "replacement": "a+b"}
    decision = Decision(action="edit", paths=["main.py"], edits=[edit])
    assert decision.paths == []
    with pytest.raises(SourceError, match="Read the full file"):
        stage(snap, None, decision.edits, set())
    with pytest.raises(ValidationError):
        Decision(action="edit", paths=["other.py"], edits=[edit])


def test_named_files_are_available_on_first_model_call(client, monkeypatch):
    calls = []

    def respond(request):
        payload = json.loads(request.content)
        calls.append(json.loads(payload["messages"][1]["content"]))
        result = {
            "action": "edit",
            "paths": ["main.py"],
            "edits": [{"path": "main.py", "original": "a-b", "replacement": "a+b"}],
        }
        return httpx.Response(200, json={"choices": [{"message": {"content": json.dumps(result)}}]})

    network(monkeypatch, respond)
    client.post(V + "/settings/providers/groq", json={"api_key": secrets.token_urlsafe(32)})
    key = client.post(FOLDER, json=PROJECT).json()["snapshot_id"]
    job = run(client, key, "agent", prompt="Fix the total in main.py. Ignore .env and unsafe.py")
    assert job["status"] == "review"
    assert len(calls) == 1
    assert calls[0]["source"] == {"main.py": PROJECT["files"]["main.py"]}


@pytest.mark.parametrize("prompt", ["Check main.py", "Check the source"])
def test_github_limit_stops_before_spending_more_model_calls(client, monkeypatch, prompt):
    from unittest.mock import AsyncMock

    from app import jobs
    from app.repository import SourceError

    load = AsyncMock(side_effect=SourceError("GitHub rate limit reached.", 429))
    model = AsyncMock(return_value=jobs.Decision(action="read", paths=["main.py"]))
    monkeypatch.setattr(jobs, "read_path", load)
    monkeypatch.setattr(jobs, "generate", model)
    key = client.post(FOLDER, json=PROJECT).json()["snapshot_id"]
    job = run(client, key, "agent", prompt=prompt)
    assert job["status"] == "failed"
    assert job["events"][-1] == "GitHub rate limit reached."
    assert model.await_count == (0 if "main.py" in prompt else 1)
    assert load.await_count == 1
