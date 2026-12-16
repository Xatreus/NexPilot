"""Private GitHub connections, explicit CI actions and reviewed pull requests."""

import asyncio
import json
import re
from urllib.parse import quote

import httpx
from cryptography.fernet import InvalidToken
from fastapi import APIRouter
from pydantic import BaseModel, Field, SecretStr

from app.db import Credential, SessionLocal, record_inspection, scoped
from app.models import SnapshotId
from app.providers import _cipher
from app.repository import (
    MAX_FILE,
    Snapshot,
    SourceError,
    allowed,
    fetch,
    folder_snapshot,
    read_text,
    snapshot,
)

router = APIRouter(prefix="/api/v1")


class Folder(BaseModel):
    has_npm_lock: bool = False
    name: str = Field(min_length=1, max_length=100, pattern=r"^[^/\\\x00-\x1f]+$")
    files: dict[str, str] = Field(min_length=1, max_length=150)


@router.post("/repositories/folder")
def import_folder(request: Folder):
    texts = {}
    for path, content in request.files.items():
        if allowed(path):
            clean = read_text(content.encode())
            if clean:
                texts[path] = clean
    if not texts:
        raise SourceError("No eligible source files found in this folder.", 422)
    paths = list(texts)
    if request.has_npm_lock:
        paths.append("package-lock.json")
    snap = folder_snapshot(request.name, texts, paths)
    record_inspection("folder", request.name)
    return snap.report


class Connection(BaseModel):
    token: SecretStr


def connection():
    with SessionLocal() as db:
        item = db.get(Credential, scoped("github"))
        if not item:
            return None
        try:
            data = json.loads(_cipher().decrypt(item.ciphertext))
            if data["id"] != scoped("github"):
                raise InvalidToken
            return data
        except (InvalidToken, ValueError, KeyError) as exc:
            raise SourceError("Unlock or reconnect your GitHub account.", 503) from exc


def github_key():
    data = connection()
    if not data:
        raise SourceError("Connect GitHub in Settings to use this action.", 409)
    return data["key"]


def client(key=None):
    headers = {"Accept": "application/vnd.github+json", "X-GitHub-Api-Version": "2022-11-28"}
    if key:
        headers["Authorization"] = "Bearer " + key
    return httpx.AsyncClient(
        base_url="https://api.github.com",
        timeout=15,
        follow_redirects=False,
        trust_env=False,
        headers=headers,
    )


async def call(http, method, path, **kwargs):
    try:
        async with http.stream(method, path, **kwargs) as response:
            if response.status_code in {401, 403, 404}:
                raise SourceError(
                    "GitHub denied access. Check the token and repository permissions.", 403
                )
            if response.status_code in {409, 422}:
                raise SourceError(
                    "GitHub rejected the change. Check branch rules and existing PRs.", 409
                )
            response.raise_for_status()
            if response.status_code in {202, 204}:
                return {}
            body = bytearray()
            async for chunk in response.aiter_bytes(16384):
                body.extend(chunk)
                if len(body) > 1_000_000:
                    raise SourceError("GitHub result is too large.")
            result = json.loads(body)
            if not isinstance(result, dict):
                raise ValueError
            return result
    except (httpx.HTTPError, ValueError) as exc:
        raise SourceError("Could not confirm the action. Check GitHub before retrying.") from exc


@router.post("/settings/github")
async def connect(details: Connection):
    key = details.token.get_secret_value()
    if not re.fullmatch("[a-zA-Z0-9_-]{16,255}", key):
        raise SourceError("Enter a GitHub personal access token.", 422)
    async with client(key) as http:
        data = await call(http, "GET", "/user")
    if not re.fullmatch("[A-Za-z0-9-]{1,39}", data.get("login", "")):
        raise SourceError("GitHub did not confirm the account.")
    uid = scoped("github")
    payload = json.dumps({"id": uid, "login": data["login"], "key": key}).encode()
    with SessionLocal() as db:
        db.merge(Credential(provider=uid, ciphertext=_cipher(True).encrypt(payload)))
        db.commit()
    return {"connected": True}


@router.get("/settings/github")
def status():
    info = connection()
    return {"connected": bool(info), "login": info["login"] if info else None}


@router.delete("/settings/github", status_code=204)
def disconnect():
    with SessionLocal() as db:
        item = db.get(Credential, scoped("github"))
        if item:
            db.delete(item)
            db.commit()


async def read_path(snap: Snapshot, path: str):
    if path in snap.texts:
        return snap.texts[path]
    if not snap.report.url or path not in snap.paths or not allowed(path) or len(snap.texts) >= 48:
        raise SourceError("This file is unavailable for reading or editing.", 422)
    async with client(github_key() if snap.report.authenticated else None) as http:
        try:
            data = await fetch(
                http,
                f"/repos/{snap.report.repository}/contents/{quote(path, safe='/')}",
                limit=MAX_FILE,
                headers={"Accept": "application/vnd.github.raw+json"},
                params={"ref": snap.report.revision},
            )
        except httpx.HTTPError as exc:
            raise SourceError("GitHub could not read the requested file.") from exc
    text = read_text(data)
    if not text:
        raise SourceError("This file is empty, oversized, binary or filtered.", 422)
    snap.texts[path] = text
    snap.report.indexed_files = sorted(snap.texts)
    return text


class RetryRun(BaseModel):
    snapshot_id: SnapshotId
    run_id: int = Field(gt=0)
    confirm: bool


@router.post("/ci/retry")
async def retry(request: RetryRun):
    report = snapshot(request.snapshot_id).report
    if not request.confirm or not report.url:
        raise SourceError("Confirm the selected GitHub Actions run.", 422)
    run = next((r for r in report.runs if r.url.endswith(f"/{request.run_id}")), None)
    if not run or run.status not in {"failure", "timed_out"}:
        raise SourceError("Choose a failed run from this repository.", 422)
    path = f"/repos/{report.repository}/actions/runs/{request.run_id}"
    async with client(github_key()) as http:
        current = await call(http, "GET", path)
        if (
            current.get("status") != "completed"
            or current.get("conclusion") != run.status
            or current.get("head_sha", "")[:7] != run.commit
        ):
            raise SourceError("The run changed. Refresh CI before retrying.", 409)
        await call(http, "POST", path + "/rerun-failed-jobs", json={})
    run.status = "queued"
    record_inspection("retry", f"{report.repository} / {run.number}")
    return {"status": "queued", "url": run.url}


async def publish(snap: Snapshot, job):
    """Publish one atomic tree to a new ref. Never update an existing branch."""
    report = snap.report
    base = "/repos/" + report.repository
    branch = "nexpilot/task-" + job.id[:16]
    title = job.task.splitlines()[0][:140]
    async with asyncio.timeout(65), client(github_key()) as http:
        if not job.branch:
            current = await call(
                http, "GET", base + "/git/ref/heads/" + quote(report.default_branch, safe="/")
            )
            if current["object"]["sha"] != report.revision:
                raise SourceError("The default branch moved. Refresh and run the task again.", 409)
            commit = await call(http, "GET", base + "/git/commits/" + report.revision)
            files = [
                {
                    "path": e.path,
                    "mode": snap.modes.get(e.path, "100644"),
                    "type": "blob",
                    "content": e.content,
                }
                for e in job.changes
            ]
            tree = await call(
                http,
                "POST",
                base + "/git/trees",
                json={"base_tree": commit["tree"]["sha"], "tree": files},
            )
            created = await call(
                http,
                "POST",
                base + "/git/commits",
                json={"message": title, "tree": tree["sha"], "parents": [report.revision]},
            )
            await call(
                http,
                "POST",
                base + "/git/refs",
                json={"ref": "refs/heads/" + branch, "sha": created["sha"]},
            )
            job.branch = branch
            job.commit = created["sha"]
        ref = await call(http, "GET", base + "/git/ref/heads/" + branch)
        if ref["object"]["sha"] != job.commit:
            raise SourceError("The review branch changed. Inspect it on GitHub.", 409)
        pr = await call(
            http,
            "POST",
            base + "/pulls",
            json={
                "title": title,
                "base": report.default_branch,
                "head": branch,
                "draft": True,
                "body": "Prepared in NexPilot after user review.\n\n"
                + "\n".join("- " + s for s in job.checks)
                + "\n\nReview CI before merging.",
            },
        )
        return report.url + "/pull/" + str(int(pr["number"]))


async def branch_checks(repository: str, commit: str):
    """Read Actions results for the exact commit on the new branch."""
    async with client(github_key()) as http:
        result = await call(
            http,
            "GET",
            "/repos/" + repository + "/actions/runs",
            params={"head_sha": commit, "per_page": 12},
        )
    checks = []
    for run in result.get("workflow_runs", []):
        if run.get("head_sha") != commit or not isinstance(run.get("id"), int):
            continue
        checks.append(
            {
                "name": run.get("name") or "Workflow",
                "status": run.get("conclusion") or run.get("status") or "unknown",
                "url": f"https://github.com/{repository}/actions/runs/{run['id']}",
            }
        )
    return checks
