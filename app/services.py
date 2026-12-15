"""Turn a task, a repository snapshot and CI observations into a verifiable plan."""

import re

from app.agent import complete, evidence, retrieve
from app.config import get_settings
from app.models import EngineeringPlan, PlanRequest, PlanStep
from app.repository import (
    RepositoryInputError as RepositoryInputError,
)
from app.repository import (
    Snapshot,
    github_snapshot,
    snapshot,
)
from app.repository import inspect_repository as inspect_repository
from app.repository import parse_github_url as parse_github_url

# Ordered task-specific design decisions, changes, regression checks and release risks.
PLAYBOOKS = [
    (
        r"\b(auth\w*|login|sign.?in|api key|oauth|session)\b",
        "Decide which routes are public and how sessions expire. Define 401 and 403 responses.",
        "Add one shared identity check at the request boundary. Keep "
        "credentials out of responses and logs.",
        "Exercise valid, missing, expired and insufficiently privileged requests.",
        "Existing clients may lose access. Document migration and token rotation.",
    ),
    (
        r"\b(cach\w*|redis|latency|performance)\b",
        "Measure baseline latency and define key scope, invalidation rules and a freshness budget.",
        "Cache successful reads only. Invalidate on writes and fall back to the "
        "original read on timeout.",
        "Verify misses, hits, expiry, concurrent requests and isolation between accounts.",
        "Stale or cross-account data could reach callers. Keep a bypass switch.",
    ),
    (
        r"\b(migrat\w*|database|schema|sql\w*|storage)\b",
        "Describe existing records, nullability and backward compatibility during rollout.",
        "Introduce an additive schema change and an idempotent backfill before switching reads.",
        "Test upgrade from populated and empty stores, repeat the backfill and rehearse recovery.",
        "Long writes may lock existing tables. Bound batch size and verify backups.",
    ),
    (
        r"\b(ci|pipeline|workflow|github actions|build|lint)\b",
        "Identify the failing job or missing gate. Match its runtime and dependency versions.",
        "Split dependency setup, lint and tests into named steps. Restrict workflow permissions.",
        "Check a passing revision and a controlled failing fixture. Verify the "
        "failing step is visible.",
        "A new required job can block merges. Check trigger filters and branch protections.",
    ),
    (
        r"\b(deploy\w*|container\w*|docker\w*|production|incident|monitor\w*|rollout)\b",
        "Define the health probe, error budget, rollback threshold and last known good revision.",
        "Version the runtime configuration. Add readiness checks and record the "
        "recovery command in a runbook.",
        "Smoke-test the candidate in staging and verify recovery after a failed health check.",
        "Mismatched configuration can cause downtime. Compare staging and production settings.",
    ),
    (
        r"\b(rate.?limit\w*|throttl\w*|quota\w*)\b",
        "Define per-client quotas, burst capacity and the window. Decide who is exempt.",
        "Enforce the limit at the API boundary. Return 429 with a Retry-After header.",
        "Check the first blocked request, window reset, concurrency and client isolation.",
        "Shared addresses can group unrelated users. Monitor rejected requests by client.",
    ),
    (
        r"\b(api|validation|request\w*|endpoint\w*|route\w*)\b",
        "Specify request fields, response codes and the public error shape for existing clients.",
        "Validate input at the route boundary and keep business logic in a "
        "separately testable service.",
        "Cover valid input, a malformed payload, boundary values and downstream timeouts.",
        "A stricter contract may break existing clients. Capture current responses as fixtures.",
    ),
    (
        r"\b(test\w*|bug|fix|regression|fail\w*)\b",
        "Reduce the issue to a reproducible input and write down expected and observed behavior.",
        "Add a failing regression case, fix the responsible branch and preserve "
        "the surrounding contract.",
        "Confirm the case fails on the old revision and passes on the new one. "
        "Run adjacent suites.",
        "A passing test may hide an environment dependency. Repeat it in a clean environment.",
    ),
    (
        r"\b(ui|dashboard|page|screen|frontend|mobile)\b",
        "Specify keyboard flow and loading, empty, success and failure states.",
        "Connect view state to the existing data contract and keep navigation "
        "usable on small screens.",
        "Walk the primary flow on desktop and mobile, including keyboard "
        "navigation and a failed request.",
        "Stale responses can overwrite newer selections. Test quick navigation between views.",
    ),
]


def deterministic_plan(request: PlanRequest, snap: Snapshot | None = None) -> EngineeringPlan:
    task = request.task.strip()
    report = snap.report if snap else None
    refs = retrieve(snap, task) if snap else []
    mapping = report.file_map if report else {}

    def paths(group, default):
        return ", ".join(mapping.get(group, [])[:2]) or default

    target = next(
        (
            r.path
            for r in refs
            if r.path in mapping.get("Modules", []) or r.path in mapping.get("Entry points", [])
        ),
        paths("Entry points", "the entry point"),
    )
    tests = paths("Automated tests", "a new focused test file")
    ci = paths("CI workflow", "the delivery workflow")
    choices = [book for book in PLAYBOOKS if re.search(book[0], task.lower())]
    _, design, implement, verify, risk = (
        choices[0]
        if choices
        else (
            "",
            f"Write an input and expected output for “{task[:160]}”. Define "
            "compatibility boundaries.",
            f"Implement “{task[:180]}” behind a small interface and update its callers together.",
            "Capture the example as a regression test and cover the nearest failure case.",
            "Unmapped consumers may rely on current behavior. Compare the "
            "before and after contracts.",
        )
    )
    if choices and choices[0] == PLAYBOOKS[3]:
        target = ci
    if choices and choices[0] == PLAYBOOKS[4]:
        target = paths("Container setup", paths("Deployment", target))
    clues = ", ".join(f"{r.path}:{r.start}" for r in refs[:3]) or target
    inspect = f"Trace the behavior for “{task[:150]}” through {clues}. Record a baseline."
    if report and report.runs and report.runs[0].failures:
        inspect += (
            " Review the latest failed checks in " + ", ".join(report.runs[0].failures)[:350] + "."
        )
    constraints = (
        f" Account for this constraint — {request.context[:500]}" if request.context else ""
    )
    steps = [
        ("inspect", "Trace the current behavior", inspect),
        ("design", "Define the change", design + constraints),
        ("implement", f"Update {target}", implement),
        ("test", f"Verify with {tests}", verify),
        (
            "deliver",
            "Review and release",
            f"Review the diff, confirm checks in {ci}, update "
            "the usage example and record how to revert this change.",
        ),
    ]
    if any(b in choices for b in PLAYBOOKS[3:5]):
        steps.append(
            (
                "operate",
                "Monitor the rollout",
                "Compare error rate and latency to baseline. "
                "Revert to the last healthy revision if the agreed threshold is crossed.",
            )
        )
    return EngineeringPlan(
        title=task[:120],
        summary=(
            f"Plan for {report.repository} at {report.revision[:8]}. "
            if report
            else "Task-only plan. "
        )
        + "No repository changes or commands have been executed.",
        assumptions=[
            f"Scope — {request.context[:1500]}"
            if request.context
            else "Preserve existing public behavior outside this change.",
            "The source sample may omit relevant files."
            if report
            else "Confirm paths and tools in the target checkout.",
        ],
        steps=[PlanStep(category=c, title=t, details=d) for c, t, d in steps],
        risks=[risk] + [b[4] for b in choices[1:3]],
        acceptance_criteria=[
            verify,
            *[b[3] for b in choices[1:2]],
            "The documented example works on a clean checkout and existing tests pass.",
        ],
        sources=refs,
        repository=report.repository if report else None,
    )


async def create_plan(request: PlanRequest) -> EngineeringPlan:
    snap = snapshot(request.snapshot_id) if request.snapshot_id else None
    if request.repository_url:
        snap = await github_snapshot(str(request.repository_url))
    base = deterministic_plan(request, snap)
    if not request.use_model:
        return base
    if get_settings().openrouter_api_key:
        result = await complete(
            "Plan the task. Include title, summary, assumptions, risks and acceptance_criteria "
            "(arrays of strings for the last three), steps (objects with title, details and "
            "category inspect/design/implement/test/deliver/operate). Include implementation "
            "and verification. Cite only supplied paths.",
            {
                "task": request.task,
                "context": request.context,
                "repository": base.repository,
                "sources": evidence(base.sources),
                "baseline": [s.details for s in base.steps],
            },
            EngineeringPlan,
        )
        if result and {"implement", "test"} <= {s.category for s in result.steps}:
            return result.model_copy(
                update={
                    "generated_by": "openrouter",
                    "sources": base.sources,
                    "repository": base.repository,
                    "warning": None,
                }
            )
    base.warning = "The model was unavailable or returned an incomplete plan. Using local planning."
    return base
