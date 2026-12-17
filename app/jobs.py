"""Bounded agent runs on a user's snapshot, with explicit review before any GitHub write."""

import asyncio
import hashlib
import json
import re
import time
import tomllib
import uuid
from collections import OrderedDict
from datetime import UTC, datetime
from pathlib import PurePosixPath
from typing import Literal

import yaml
from fastapi import APIRouter
from pydantic import BaseModel, ConfigDict, Field, model_validator

from app.changes import diff, safe_target
from app.db import owner, record_inspection
from app.integrations import branch_checks, publish, read_path
from app.models import ProviderId, SnapshotId
from app.providers import ProviderRoute
from app.repository import SECRET, Snapshot, SourceError, allowed, snapshot

router = APIRouter(prefix="/api/v1/jobs")


class Task(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    task: str = Field(min_length=3, max_length=2400)
    snapshot_id: SnapshotId
    tool: Literal["agent", "ci", "docker", "verify"] = "agent"
    provider: ProviderId | None = None


class Update(BaseModel):
    model_config = ConfigDict(extra="forbid")
    path: str = Field(min_length=1, max_length=250)
    original: str = Field(max_length=24000)
    replacement: str = Field(max_length=32000)


class Decision(BaseModel):
    model_config = ConfigDict(extra="forbid")
    action: Literal["read", "edit"]
    paths: list[str] = Field(default_factory=list, max_length=4)
    edits: list[Update] = Field(default_factory=list, max_length=10)

    @model_validator(mode="after")
    def consistent(self):
        if self.action == "read" and self.paths and not self.edits:
            return self
        if self.action == "edit" and self.edits:
            # Strict providers can echo edit targets in the required paths field.
            # Discard only redundant names. They never count as permission to edit.
            if set(self.paths) <= {edit.path for edit in self.edits}:
                self.paths = []
                return self
        raise ValueError("Choose one tool with arguments.")


class Change(BaseModel):
    path: str
    content: str
    patch: str
    created: bool
    before_hash: str


class Job(BaseModel):
    id: str = Field(default_factory=lambda: uuid.uuid4().hex)
    snapshot_id: str
    task: str
    repository: str
    revision: str
    remote: bool
    status: Literal[
        "running", "review", "checked", "failed", "cancelled", "publishing", "published"
    ] = "running"
    events: list[str] = Field(default_factory=list)
    changes: list[Change] = Field(default_factory=list)
    checks: list[str] = Field(default_factory=list)
    created_at: datetime = Field(default_factory=lambda: datetime.now(UTC))
    digest: str = ""
    branch: str = ""
    commit: str = ""
    pull_request: str = ""


class Approval(BaseModel):
    digest: str = Field(pattern="^[a-f0-9]{64}$")
    confirm: bool


# Never store source or draft contents in the activity database.
_jobs: OrderedDict[str, tuple[str, float, Job]] = OrderedDict()
_running: dict[str, asyncio.Task] = {}


def cleanup():
    now = time.monotonic()
    for key, (_, when, job) in list(_jobs.items()):
        if job.status not in {"running", "publishing"} and now - when >= 1800:
            _jobs.pop(key, None)


def mine():
    cleanup()
    return [job for uid, _, job in reversed(_jobs.values()) if uid == owner.get()]


@router.get("")
async def recent():
    return [j.model_dump(exclude={"changes", "checks", "events"}) for j in mine()]


@router.get("/{key}")
async def get_job(key: SnapshotId) -> Job:
    item = next((j for j in mine() if j.id == key), None)
    if not item:
        raise SourceError("Run unavailable or expired.", 404)
    return item


def check_file(path: str, text: str):
    suffix = PurePosixPath(path).suffix.lower()
    try:
        if suffix == ".py":
            compile(text, path, "exec", dont_inherit=True)
            return "Python syntax"
        if suffix == ".json":
            json.loads(text)
            return "JSON syntax"
        if suffix == ".toml":
            tomllib.loads(text)
            return "TOML syntax"
        if suffix in {".yml", ".yaml"}:
            documents = list(yaml.safe_load_all(text))
            if path.startswith(".github/workflows/"):
                if len(documents) != 1 or not isinstance(documents[0], dict):
                    raise ValueError
                spec = documents[0]
                if not (spec.get("jobs") and ("on" in spec or True in spec)):
                    raise ValueError
                return "Workflow YAML, triggers and jobs"
            return "YAML syntax"
        if PurePosixPath(path).name.lower() == "dockerfile":
            if not re.search(r"(?im)^FROM\s+\S+", text):
                raise ValueError
            return "Dockerfile base image"
    except (ValueError, SyntaxError, RecursionError, yaml.YAMLError) as exc:
        line = getattr(exc, "lineno", None)
        raise SourceError(
            "Invalid syntax or missing structure in " + path + (f" at line {line}" if line else ""),
            422,
        ) from exc
    return "Text and patch format"


def stage(snap: Snapshot, job: Job, edits: list[Update], seen: set[str]):
    pending = {}
    paths = {p.casefold() for p in snap.paths}
    blocked = paths | snap.blocked
    for edit in edits:
        path = edit.path
        safe_target(path)
        key = path.casefold()
        if (
            key in snap.blocked
            or any(str(parent).casefold() in blocked for parent in PurePosixPath(path).parents)
            or any(p.startswith(key + "/") for p in blocked)
        ):
            raise SourceError("The file conflicts with another project path.", 422)
        if path in snap.paths:
            if path not in seen or path not in snap.texts:
                raise SourceError("Read the full file before editing " + path, 422)
        elif (key in paths and path not in pending) or any(
            "incomplete" in s for s in snap.report.limitations
        ):
            raise SourceError("Cannot safely create " + path + " in this tree.", 422)
        if path not in pending:
            paths.add(key)
            blocked.add(key)
        current = pending.get(path, snap.texts.get(path, ""))
        if current:
            if not edit.original or current.count(edit.original) != 1:
                raise SourceError("Use a unique, exact source match in " + path, 422)
            after = current.replace(edit.original, edit.replacement, 1)
        else:
            if edit.original or not edit.replacement:
                raise SourceError("New files must have an empty original and full content.", 422)
            after = edit.replacement
        if re.search(r"[\x00-\x08\x0b-\x1f\u202a-\u202e\u2066-\u2069]", after):
            raise SourceError("The proposed change contains unsupported characters.", 422)
        pending[path] = after
    if not pending or len(pending) > 6 or sum(len(t.encode()) for t in pending.values()) > 160000:
        raise SourceError("Keep a change to 1–6 files and 160 KB.", 422)
    checks = []
    changes = []
    for path, after in pending.items():
        before = snap.texts.get(path, "")
        patch = diff(path, before, after)
        if not before:
            patch = patch.replace("--- a/" + path + "\n", "--- /dev/null\n", 1)
        checks.append(f"{check_file(path, after)} passed · {path}")
        changes.append(
            Change(
                path=path,
                content=after,
                patch=patch,
                created=not before,
                before_hash=hashlib.sha256(before.encode()).hexdigest(),
            )
        )
    job.checks = checks
    job.changes = changes
    job.digest = hashlib.sha256(
        (job.revision + "\0" + "".join(c.patch for c in changes)).encode()
    ).hexdigest()
    job.events.append(
        f"Prepared and checked {len(changes)} file{'s' if len(changes) != 1 else ''}."
        " Review the diff before applying."
    )
    job.status = "review"


def create_ci(snap: Snapshot):
    paths = snap.paths
    steps = []
    if ".github/workflows/project-checks.yml" in paths:
        raise SourceError("Project checks already exist. Use the agent to update them.", 422)
    if "package.json" in paths:
        if "package-lock.json" not in paths:
            raise SourceError(
                "Node CI needs a package-lock.json. Add a lockfile or use the AI agent.", 422
            )
        scripts = json.loads(snap.texts.get("package.json", "{}")).get("scripts", {})
        commands = [f"npm run {task}" for task in ("lint", "test", "build") if task in scripts]
        if not commands:
            raise SourceError("No lint, test or build scripts found in package.json.", 422)
        steps.extend(
            [
                {"uses": "actions/setup-node@v4", "with": {"node-version": "22"}},
                {"run": "npm ci"},
                *[{"run": c} for c in commands],
            ]
        )
    if (
        "pyproject.toml" in paths
        or "requirements.txt" in paths
        or any(p.endswith(".py") for p in paths)
    ):
        steps.append({"uses": "actions/setup-python@v5", "with": {"python-version": "3.12"}})
        if "requirements.txt" in paths:
            steps.append({"run": "python -m pip install -r requirements.txt"})
        elif "pyproject.toml" in paths:
            project = tomllib.loads(snap.texts.get("pyproject.toml", "")).get("project", {})
            if project:
                target = "'.[dev]'" if "dev" in project.get("optional-dependencies", {}) else "."
                steps.append({"run": "python -m pip install " + target})
        steps.append({"run": "python -m compileall -q ."})
        if any(p.endswith(".py") and PurePosixPath(p).name.startswith("test_") for p in paths):
            steps.extend([{"run": "python -m pip install pytest"}, {"run": "python -m pytest -q"}])
    if not steps:
        raise SourceError(
            "The CI generator supports Python and npm. Use the agent for this stack.", 422
        )
    workflow = {
        "name": "Project checks",
        "on": {"pull_request": {}, "workflow_dispatch": {}},
        "permissions": {"contents": "read"},
        "jobs": {
            "verify": {
                "runs-on": "ubuntu-latest",
                "timeout-minutes": 15,
                "steps": [{"uses": "actions/checkout@v4"}, *steps],
            }
        },
    }
    return [
        Update(
            path=".github/workflows/project-checks.yml",
            original="",
            replacement=yaml.safe_dump(workflow, sort_keys=False),
        )
    ]


def create_docker(snap: Snapshot):
    if "Dockerfile" in snap.paths:
        raise SourceError("A Dockerfile already exists. Use the AI agent to update it.", 422)
    ignore = ".git\n.env*\n*.pem\n*.key\nnode_modules\n.venv\n__pycache__\n*.db\ndata/\n"
    if "package-lock.json" in snap.paths and "start" in json.loads(
        snap.texts.get("package.json", "{}")
    ).get("scripts", {}):
        contents = (
            "FROM node:22-bookworm-slim\nWORKDIR /app\nCOPY package*.json ./\n"
            'RUN npm ci --omit=dev\nCOPY --chown=node:node . .\nUSER node\nCMD ["npm", "start"]\n'
        )
    else:
        entry = next((p for p in ("app/main.py", "main.py", "app.py") if p in snap.texts), None)
        if not entry or "requirements.txt" not in snap.paths:
            raise SourceError(
                "Use the AI agent for a custom entry point or dependency manager.", 422
            )
        contents = (
            "FROM python:3.12-slim\nWORKDIR /app\nENV PYTHONDONTWRITEBYTECODE=1\n"
            "COPY requirements.txt .\nRUN pip install --no-cache-dir -r requirements.txt\n"
            "COPY --chown=10001:10001 . .\nUSER 10001:10001\n"
        )
        if re.search(r"(?m)^app\s*=\s*FastAPI\(", snap.texts[entry]):
            dependencies = snap.texts.get("requirements.txt", "")
            if not re.search(r"(?im)^\s*(uvicorn\b|fastapi\[standard\])", dependencies):
                contents = contents.replace(
                    "-r requirements.txt\n", "-r requirements.txt uvicorn\n"
                )
            target = entry[:-3].replace("/", ".") + ":app"
            contents += (
                "EXPOSE 8000\nCMD "
                + json.dumps(
                    ["python", "-m", "uvicorn", target, "--host", "0.0.0.0", "--port", "8000"]
                )
                + "\n"
            )
        else:
            contents += "CMD " + json.dumps(["python", entry]) + "\n"
    updates = [Update(path="Dockerfile", original="", replacement=contents)]
    if ".dockerignore" not in snap.paths:
        updates.append(Update(path=".dockerignore", original="", replacement=ignore))
    return updates


GUIDE = (
    "Implement the user's coding task. Use action read with paths and empty edits for missing "
    "files. Use action edit with empty paths once source contains the files you need. "
    "For an existing file each original must be a SHORT unique exact substring of source. "
    "Use several small edits instead of rewriting a file. Replacement is the new substring. "
    "Only new files use an empty original and full replacement. Use LF. Up to six files. "
    "If validation fails, resubmit all edits against the original source."
)
EXAMPLES = (
    ' Examples: {"action":"read","paths":["relative/path"],"edits":[]} or '
    '{"action":"edit","paths":[],"edits":[{"path":"relative/path",'
    '"original":"exact substring","replacement":"updated text"}]}.'
)


async def agent(snap: Snapshot, job: Job, provider: ProviderId):
    keywords = set(re.findall(r"[a-z0-9]{3,}", job.task.lower()))

    def relevance(path):
        terms = set(re.findall(r"[a-z0-9]{3,}", path.lower()))
        return -len(keywords & terms), path not in snap.texts, len(path), path

    catalog = sorted([p for p in snap.paths if allowed(p)], key=relevance)
    sources = {}
    feedback = ""
    # Respect the smaller per-minute limits on hosted model plans.
    route = ProviderRoute(provider)
    limit = 14000 if provider == "groq" else 44000
    history = []

    def instructions(name):
        guide = GUIDE if name == "groq" else GUIDE + EXAMPLES
        if sources:
            guide += " The files in source have already been read. Submit edits now."
        return guide

    async def read(path: str):
        if path not in catalog:
            raise SourceError("Choose a file in the supplied project.", 422)
        if path in sources:
            return
        text = await read_path(snap, path)
        if len(text) > limit:
            raise SourceError("Choose a smaller source file.", 422)
        sources[path] = text
        while sum(map(len, sources.values())) > limit:
            del sources[next(iter(sources))]
        job.events.append(f"Read {path} · {len(text.splitlines())} lines")

    # An explicit path is already a file selection. Apply the same filters and budget
    # as model-directed reads, and avoid wasting a round trip on the same request.
    mentioned = dict.fromkeys(p.rstrip(".") for p in re.findall(r"[\w./@+-]+", job.task))
    for path in [p for p in mentioned if p in catalog][:4]:
        try:
            await read(path)
        except SourceError as exc:
            if exc.status != 422:
                raise
            job.events.append(f"Could not load {path} · {exc}")

    for _ in range(6):
        job.events.append(
            "Selecting files and edits" if not feedback else "Revising the proposed change"
        )
        answer = await route.run(
            instructions,
            {
                "steps": history,
                "task": job.task,
                "files": catalog[: 100 if provider == "groq" else 350],
                "workflow_failures": [r.failures for r in snap.report.runs if r.failures][:2],
                "source": sources,
                "validation": feedback,
            },
            Decision,
            events=job.events,
        )
        history.append(
            {"action": answer.action, "paths": answer.paths or [e.path for e in answer.edits]}
        )
        try:
            if answer.action == "read":
                if all(path in sources for path in answer.paths):
                    raise SourceError("Those files are in source. Submit the edit action.", 422)
                for path in answer.paths:
                    await read(path)
                feedback = ""
                continue
            job.events.append("Checking exact matches and validating the edited files")
            stage(snap, job, answer.edits, set(sources))
            return
        except SourceError as exc:
            # A model can repair a bad edit, but cannot restore upstream access.
            if exc.status != 422:
                raise
            feedback = str(exc)
            history[-1]["error"] = feedback
            job.events.append("Validation · " + feedback)
    raise SourceError("The agent reached its six-step limit. Narrow the task and retry.", 422)


async def execute(job: Job, snap: Snapshot, request: Task):
    try:
        async with asyncio.timeout(140):
            job.events.append(
                f"Inspected {len(snap.paths)} project path{'s' if len(snap.paths) != 1 else ''} "
                f"at {job.revision[:8]}"
            )
            if request.tool == "agent":
                await agent(snap, job, request.provider)
            elif request.tool == "verify":
                failures = 0
                for path, text in list(snap.texts.items()):
                    try:
                        check = check_file(path, text)
                        if check != "Text and patch format":
                            job.checks.append(f"{check} passed · {path}")
                    except SourceError as exc:
                        failures += 1
                        job.checks.append(str(exc))
                if not job.checks:
                    raise SourceError("No supported syntax checks for the selected files.", 422)
                job.events.append(f"{len(job.checks)} syntax checks · {failures} failed")
                job.status = "failed" if failures else "checked"
            else:
                job.events.append("Reading manifests and identifying project entry points")
                if snap.report.url:
                    for name in (
                        "requirements.txt",
                        "pyproject.toml",
                        "package.json",
                        "app/main.py",
                        "main.py",
                        "app.py",
                    ):
                        if name in snap.paths and name not in snap.texts:
                            try:
                                await read_path(snap, name)
                            except SourceError:
                                continue
                changes = create_ci(snap) if request.tool == "ci" else create_docker(snap)
                stage(snap, job, changes, set())
    except asyncio.CancelledError:
        job.status = "cancelled"
        job.events.append("Stopped before publication.")
    except SourceError as exc:
        job.status = "failed"
        job.events.append(str(exc))
    except TimeoutError:
        job.status = "failed"
        job.events.append("Task timed out. Try a smaller change.")
    except Exception:
        job.status = "failed"
        job.events.append("Could not process this project. Check its manifests and retry.")
    finally:
        _running.pop(job.id, None)
        record_inspection("task", f"{job.status} / {job.task}")


@router.post("", status_code=202)
async def start(request: Task) -> Job:
    snap = snapshot(request.snapshot_id)
    if request.tool == "agent" and not request.provider:
        raise SourceError("Choose a provider and enable AI mode in Settings.", 422)
    if SECRET.search(request.task):
        raise SourceError("Remove sensitive text before starting a task.", 422)
    owned = mine()
    if len(_running) >= 8 or sum(j.status == "running" for j in owned) >= 2:
        raise SourceError("Wait for an active task to finish.", 429)
    if len(owned) >= 18 or len(_jobs) >= 128:
        for k, (uid, _, old) in list(_jobs.items()):
            if old.status not in {"running", "publishing"} and (
                len(owned) < 18 or uid == owner.get()
            ):
                _jobs.pop(k)
                break
    job = Job(
        snapshot_id=request.snapshot_id,
        task=request.task,
        repository=snap.report.repository,
        revision=snap.report.revision,
        remote=bool(snap.report.url),
    )
    _jobs[job.id] = (owner.get(), time.monotonic(), job)
    _running[job.id] = asyncio.create_task(execute(job, snap, request))
    return job


@router.post("/{key}/cancel")
async def cancel(key: SnapshotId):
    job = await get_job(key)
    task = _running.get(key)
    if task:
        task.cancel()
        await asyncio.gather(task, return_exceptions=True)
    return job


@router.post("/{key}/publish")
async def open_pull_request(key: SnapshotId, approval: Approval):
    job = await get_job(key)
    if (
        job.status != "review"
        or not approval.confirm
        or job.digest != approval.digest
        or not job.remote
    ):
        raise SourceError("Review and approve the current change before publishing.", 409)
    snap = snapshot(job.snapshot_id)
    job.status = "publishing"
    try:
        job.pull_request = await publish(snap, job)
        job.status = "published"
        job.events.append("Opened a draft pull request on " + job.branch)
        record_inspection("pull request", job.pull_request)
        return job
    except (KeyError, IndexError, TimeoutError, TypeError, ValueError) as exc:
        raise SourceError(
            "Could not confirm publication. Check the review branch on GitHub."
        ) from exc
    finally:
        if job.status == "publishing":
            job.status = "review"


@router.get("/{key}/ci")
async def pull_request_checks(key: SnapshotId):
    job = await get_job(key)
    if job.status != "published" or not job.commit:
        raise SourceError("Open a draft pull request before checking its CI.", 409)
    return await branch_checks(job.repository, job.commit)


async def maintain():
    from app.repository import purge_snapshots

    while True:
        await asyncio.sleep(60)
        cleanup()
        purge_snapshots()


async def stop_jobs():
    pending = list(_running.values())
    for task in pending:
        task.cancel()
    await asyncio.gather(*pending, return_exceptions=True)
