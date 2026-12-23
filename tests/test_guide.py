"""Product help is available before setup and has no project or task access."""

import asyncio
from unittest.mock import AsyncMock

import pytest
from fastapi.testclient import TestClient

from app import guide
from app.config import get_settings
from app.guide import GUIDE, GuideQuestion, Selection
from app.main import create_app


@pytest.mark.parametrize(
    ("question", "topic"),
    [
        ("What can you do?", "capabilities"),
        ("How do I connect a project?", "project"),
        ("Can you fix failing CI?", "ci_failures"),
        ("What went wrong with my last workflow? Where are the logs?", "ci_runs"),
        ("Where is CI history?", "ci_runs"),
        ("Can I change the units for build duration?", "ci_runs"),
        ("The pipeline keeps failing, can I cancel it?", "ci_failures"),
        ("Where can I ask about files in a nested directory?", "source"),
        ("How long can my question be?", "question_length"),
        ("What's the character limit for a message?", "question_length"),
        ("How can I upgrade the Python version?", "runtime"),
        ("Does git push fetch updates?", "git_sync"),
        ("This isn't working, I need help!", "troubleshoot"),
        ("Where do I paste my API key?", "ai"),
        ("Do you work with private GitHub repositories?", "private"),
        ("Can I generate CI without an API key?", "local"),
        ("Can you set up GitHub Actions?", "ci"),
        ("Can you open a PR?", "pull_requests"),
        ("Do you deploy directly to production?", "deployment"),
        ("Please refactor this function", "coding"),
        ("Can you add regression tests?", "tests"),
        ("How do I containerize my code?", "containers"),
        ("Where can I see previous tasks?", "tasks"),
        ("Which languages do you support?", "languages"),
        ("Unrelated request", "other"),
    ],
)
def test_local_guidance(question, topic, monkeypatch):
    model = AsyncMock()
    monkeypatch.setattr(guide, "complete", model)
    reply = asyncio.run(guide.guide(GuideQuestion(question=question)))
    assert reply.answer == GUIDE[topic].answer
    assert reply.destination == GUIDE[topic].destination
    model.assert_not_called()


def test_private_repo_and_keyless_mode_are_separate_requirements():
    reply = asyncio.run(
        guide.guide(GuideQuestion(question="Can I edit a private repo without an AI key?"))
    )
    assert reply.destination == "settings"
    assert GUIDE["private"].answer in reply.answer
    assert GUIDE["local"].answer in reply.answer


def test_optional_ai_selects_only_known_help_and_has_no_repository_context(monkeypatch):
    model = AsyncMock(
        side_effect=[
            Selection(topics=["containers"]),
            Selection(topics=["publish"]),
            Selection(topics=["unknown"]),
        ]
    )
    monkeypatch.setattr("app.providers.generate", model)
    with TestClient(create_app(get_settings())) as client:
        question = {"question": "Can you package my app as an image?", "provider": "groq"}
        endpoint = "/api/v1/guide"
        result = client.post(endpoint, json=question).json()
        assert result["answer"] == GUIDE["containers"].answer
        selected, _, args, _ = model.await_args.args
        assert selected == "groq"
        assert set(args) == {"question", "previous", "topics"}
        assert (
            client.post(endpoint, json={"question": "How?", "previous": "containers"}).json()[
                "topic"
            ]
            == "containers"
        )
        for _ in range(2):
            reply = client.post(endpoint, json=dict(question, question="Can you fix CI?")).json()
            assert reply["destination"] == "runs"
        assert client.get("/api/v1/jobs").json() == []
        assert client.get("/api/v1/history").json() == []


def test_guide_rejects_sensitive_text_and_unknown_fields(monkeypatch):
    model = AsyncMock()
    monkeypatch.setattr(guide, "complete", model)
    with TestClient(create_app(get_settings())) as client:
        endpoint = "/api/v1/guide"
        for bad in [
            {"question": " "},
            {"question": "x" * 401},
            {"question": "my api_key=" + "b" * 30},
            {"question": "explain", "snapshot_id": "c" * 32},
        ]:
            result = client.post(endpoint, json=dict(bad, provider="groq"))
            assert result.status_code == 422 and "b" * 30 not in result.text
    model.assert_not_called()


def test_guide_assets_and_navigation():
    with TestClient(create_app(get_settings())) as client:
        page = client.get("/").text
        assert 'aria-controls="nex-chat"' in page and 'id="nex-launcher"' in page
        assert 'id="nex-art"' not in page and "mark.svg" not in page
        assert page.count('class="bot"') == 1
        launcher = page.split('id="nex-launcher"', 1)[1].split("</button>", 1)[0]
        assert 'class="bot"' in launcher
        assert "signal.js" in page
        for asset in ("nex.css", "nex.js", "signal.js"):
            assert client.get("/static/" + asset).status_code == 200
    assert {t.destination for t in GUIDE.values()} <= {
        "connect",
        "settings",
        "ask",
        "overview",
        "activity",
        "jobs",
        "runs",
        "plan",
    }
