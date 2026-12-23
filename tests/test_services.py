import asyncio
from unittest.mock import patch

import pytest

from app.models import PlanRequest
from app.services import RepositoryInputError, create_plan, deterministic_plan, parse_github_url


def test_parse_github_repository_url():
    assert parse_github_url("https://github.com/fastapi/fastapi") == ("fastapi", "fastapi")
    assert parse_github_url("https://github.com/fastapi/fastapi.git") == ("fastapi", "fastapi")


def test_planning_preserves_explicit_constraints_in_both_modes():
    request = PlanRequest(
        task="Convert records with exactly one output, local only", use_model=True
    )
    local = deterministic_plan(request)
    generated = local.model_copy(update={"acceptance_criteria": ["Verify output"]})
    with patch("app.services.complete", return_value=(generated, "groq")):
        live = asyncio.run(create_plan(request))
    for plan in (local, live):
        checks = " ".join(plan.acceptance_criteria)
        assert "zero, one and two" in checks
        assert "network access blocked" in checks


@pytest.mark.parametrize(
    "url",
    [
        "http://github.com/owner/repo",
        "https://evil.example/owner/repo",
        "https://github.com/owner/repo/tree/main",
        "https://github.com/owner",
    ],
)
def test_reject_unsupported_repository_urls(url):
    with pytest.raises(RepositoryInputError):
        parse_github_url(url)


def test_deterministic_plan_has_verification_and_criteria():
    plan = deterministic_plan(PlanRequest(task="Add API key authentication to my service"))
    assert plan.generated_by == "deterministic"
    assert any(step.category == "test" for step in plan.steps)
    assert plan.acceptance_criteria
    assert "No repository changes" in plan.summary


def test_devops_task_includes_operational_readiness():
    plan = deterministic_plan(PlanRequest(task="Prepare CI/CD pipeline for production deployment"))
    assert any(step.category == "operate" for step in plan.steps)


@pytest.mark.parametrize(
    ("task", "required"),
    [
        ("Migrate login sessions to a new database", ("session", "backfill")),
        ("Add offline support to the dashboard", ("connectivity", "keyboard")),
        ("Speed up slow CSV imports", ("p95", "encoding")),
        ("Add a fast status widget", ("p95", "keyboard", "reduced motion")),
    ],
)
def test_local_plan_combines_requirements(task, required):
    plan = deterministic_plan(PlanRequest(task=task))
    details = " ".join(s.details for s in plan.steps if s.category in {"design", "implement"})
    assert all(word in details.lower() for word in required)


def test_avoid_irrelevant_playbooks_and_model_anchoring():
    request = PlanRequest(task="Build a mobile viewer using minimal device storage", use_model=True)
    with patch("app.services.complete", return_value=(None, None)) as model:
        plan = asyncio.run(create_plan(request))
    assert "baseline" not in model.await_args.args[1]
    assert "conflict" in model.await_args.args[0]
    assert "backfill" not in plan.model_dump_json()
    assert not any(step.category == "operate" for step in plan.steps)


def test_create_plan_falls_back_without_provider_key():
    with patch("app.services.get_settings") as settings:
        settings.return_value.openrouter_api_key = None
        plan = asyncio.run(create_plan(PlanRequest(task="Add caching to the API response layer")))
    assert plan.generated_by == "deterministic"
