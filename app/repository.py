"""Read a user-selected project into a bounded, tenant-scoped snapshot."""

import asyncio
import hashlib
import json
import re
import time
import uuid
from collections import Counter, OrderedDict
from dataclasses import dataclass, field
from datetime import UTC, datetime
from pathlib import Path, PurePosixPath
from threading import RLock
from urllib.parse import quote, urlsplit

import httpx

from app.config import get_settings
from app.conversations import Conversations
from app.db import owner as workspace
from app.models import RepositoryFinding, RepositoryReport, WorkflowRun

MAX_FILE = 48 * 1024
MAX_FILES = 18
MAX_TREE = 25000
LANGUAGES = {
    ".py": "Python",
    ".js": "JavaScript",
    ".jsx": "JavaScript",
    ".ts": "TypeScript",
    ".tsx": "TypeScript",
    ".rs": "Rust",
    ".go": "Go",
    ".rb": "Ruby",
    ".java": "Java",
    ".cs": "C#",
    ".cpp": "C++",
    ".c": "C",
    ".php": "PHP",
    ".kt": "Kotlin",
    ".vue": "Vue",
    ".html": "HTML",
    ".css": "CSS",
    ".swift": "Swift",
    ".sh": "Shell",
    ".tf": "Terraform",
}
MANIFESTS = {
    "pyproject.toml",
    "package.json",
    "requirements.txt",
    "cargo.toml",
    "go.mod",
    "gemfile",
    "pom.xml",
    "composer.json",
    "build.gradle",
    "build.gradle.kts",
}
EXCLUDED = {
    "node_modules",
    "vendor",
    "dist",
    "build",
    "target",
    "out",
    "venv",
    "__pycache__",
    "coverage",
    "generated",
    "migrations",
    "fixtures",
}
SECRET = re.compile(
    r"(?:gsk_|nvapi-|AIza)[\w-]{16,}|-----BEGIN [A-Z ]*PRIVATE KEY|"
    r"(?:gh[pousr]_|github_pat_|sk-(?:or-v1-)?)[\w-]{16,}"
    r"|AKIA[A-Z0-9]{16}|(?:password|secret|api[_-]?key|token)['\"]?\s*[:=]\s*"
    r"(?!SecretStr\b|settings\.)(?:['\"]?[\w+/=-]{8,})"
    r"|://[^/\s:]+:[^/\s@]+@",
    re.I,
)


class RepositoryInputError(ValueError):
    pass


class SourceError(Exception):
    def __init__(self, message: str, status: int = 502):
        super().__init__(message)
        self.status = status


def parse_github_url(url: str) -> tuple[str, str]:
    parts = urlsplit(url)
    match = re.fullmatch(
        r"/([a-zA-Z0-9][\w-]{0,38})/([a-zA-Z0-9_.-]{1,104})/?", parts.path, re.ASCII
    )
    if (
        parts.scheme != "https"
        or parts.netloc.lower() not in {"github.com", "www.github.com"}
        or parts.query
        or parts.fragment
        or not match
    ):
        raise RepositoryInputError("Use a URL like https://github.com/owner/repo.")
    owner, name = match.groups()
    name = name.removesuffix(".git")
    if name in {"", ".", ".."} or len(name) > 100 or "_" in owner:
        raise RepositoryInputError("Invalid GitHub repository name.")
    return owner, name


def allowed(path: str) -> bool:
    if path in {".dockerignore", ".gitignore"}:
        return True
    if not re.fullmatch(r"[\w./@+-]{1,250}", path, re.ASCII):
        return False
    parts = path.lower().split("/")
    if any(
        not p
        or p in EXCLUDED
        or (p.startswith(".") and p != ".github")
        or p.endswith(".")
        or re.search(r"secrets?|credentials?|private|password|tokens?|\.min\.", p)
        for p in parts
    ):
        return False
    name = parts[-1]
    return (
        name in MANIFESTS
        or name
        in {
            "dockerfile",
            "readme",
            "makefile",
            "procfile",
            "tsconfig.json",
            "pytest.ini",
            "vite.config.json",
        }
        or PurePosixPath(name).suffix in {*LANGUAGES, ".md", ".mdx", ".rst", ".yml", ".yaml"}
    )


def read_text(data: bytes) -> str | None:
    if not data or len(data) > MAX_FILE or b"\0" in data:
        return None
    try:
        text = data.decode("utf-8").replace("\r\n", "\n")
    except UnicodeError:
        return None
    if SECRET.search(text) or any(len(line) > 2000 for line in text.splitlines()):
        return None
    return text


def category(path: str) -> str:
    p = path.lower()
    file = PurePosixPath(p)
    if set(file.parts) & EXCLUDED:
        return "Other"
    if p.startswith(".github/workflows/") and file.suffix in {".yaml", ".yml"}:
        return "CI workflow"
    if file.name == "security.md":
        return "Security policy"
    if file.name in MANIFESTS or file.suffix == ".csproj":
        return "Dependency manifest"
    if file.name.startswith("dockerfile") or re.fullmatch(
        r"(docker-)?compose(\..+)?\.ya?ml", file.name
    ):
        return "Container setup"
    if file.suffix in {".md", ".mdx", ".rst"} or file.name == "readme":
        return "Documentation"
    if file.suffix == ".tf":
        return "Deployment"
    if file.suffix in LANGUAGES:
        if set(file.parts) & {"tests", "test", "__tests__", "spec"} or re.search(
            r"(^test_|[._](test|spec)\.|test\.(java|cs)$)", file.name
        ):
            return "Automated tests"
        if file.stem in {
            "main",
            "app",
            "index",
            "manage",
            "server",
            "cli",
            "wsgi",
            "asgi",
            "program",
        }:
            return "Entry points"
        return "Modules"
    if set(file.parts) & {"k8s", "deploy", "helm", "kubernetes"} or file.name in {
        "procfile",
        "render.yaml",
        "fly.toml",
        "vercel.json",
    }:
        return "Deployment"
    return "Other"


def priority(path: str):
    name = PurePosixPath(path).name.lower()
    group = category(path)
    rank = {
        "CI workflow": 2,
        "Dependency manifest": 3,
        "Entry points": 4,
        "Container setup": 5,
        "Deployment": 6,
        "Automated tests": 7,
        "Modules": 8,
        "Documentation": 9,
    }.get(group, 10)
    if name.startswith("readme") or "runbook" in name:
        rank = 1
    return rank, path.count("/"), len(path), path


def select_files(paths: list[str]):
    # Reserve a slot per category before filling the rest in priority order.
    candidates = sorted(filter(allowed, paths), key=priority)
    first = {}
    for path in candidates:
        first.setdefault(category(path), path)
    return list(dict.fromkeys([*first.values(), *candidates]))[:MAX_FILES]


CHECKS = {
    "Documentation": "Document setup, configuration and a complete example in the README.",
    "Automated tests": "Add a regression test for the main entry point and a failure case.",
    "CI workflow": "Run the test suite and lint on pull requests with read-only permissions.",
    "Dependency manifest": "Declare supported runtimes and pin build dependencies.",
    "Container setup": "If deploying a container, document the image, startup and health probe.",
    "Security policy": "Describe supported versions and a private reporting channel.",
}


def guidance(label: str, paths: list[str], texts: dict[str, str]) -> str:
    sample = next((texts[p] for p in paths if p in texts), "")
    if label == "CI workflow" and sample:
        checks = re.findall(r"(?m)^\s*-?\s*run:\s*([^\n]{1,120})", sample)
        return (
            "Workflow commands include " + ", ".join(checks[-3:])
            if checks
            else ("Review job permissions and required checks in the workflow.")
        )
    if label == "Container setup" and sample:
        base = re.findall(r"(?im)^FROM\s+(\S+)", sample)
        if base:
            user = re.findall(r"(?im)^USER\s+(\S+)", sample[sample.lower().rfind("from ") :])
            return f"Final image {base[-1]}. " + (
                f"Declared user {user[-1]}." if user else "Verify the inherited runtime user."
            )
        return "Verify published ports, service dependencies and health checks."
    return {
        "Documentation": "Confirm setup instructions work from a clean checkout.",
        "Automated tests": "Check that CI runs these tests for every pull request.",
        "Security policy": "Verify the reporting channel is current.",
        "Dependency manifest": "Review version constraints and lockfile consistency.",
    }.get(label, "Review this configuration against the target environment.")


@dataclass
class Snapshot:
    report: RepositoryReport
    texts: dict[str, str]
    workspace: str
    paths: set[str]
    modes: dict[str, str]
    blocked: set[str]
    chats: Conversations = field(
        default_factory=lambda: Conversations(capacity=16), repr=False, compare=False
    )


_lock = RLock()
_cache: OrderedDict[str, tuple[float, Snapshot]] = OrderedDict()


def clear_chats():
    with _lock:
        for _, snap in _cache.values():
            if snap.workspace == workspace.get():
                snap.chats.clear()


def purge_snapshots():
    with _lock:
        now = time.monotonic()
        for key, (created, _) in list(_cache.items()):
            if now - created >= 1800:
                del _cache[key]


def snapshot(key: str) -> Snapshot:
    with _lock:
        return _lookup(key)


def _lookup(key: str) -> Snapshot:
    item = _cache.get(key)
    if item and item[1].workspace != workspace.get():
        raise SourceError("Project not found.", 404)
    if not item or time.monotonic() - item[0] >= 1800:
        _cache.pop(key, None)
        raise SourceError("Snapshot expired. Reload the repository to continue.", 410)
    _cache.move_to_end(key)
    return item[1]


def assemble(
    repository: str,
    revision: str,
    paths: list[str],
    texts: dict[str, str],
    *,
    url: str | None = None,
    metadata: dict | None = None,
    runs=None,
    warnings=None,
    partial=False,
    modes=None,
    blocked=None,
    authenticated=False,
) -> Snapshot:
    metadata = metadata or {}
    groups: dict[str, list[str]] = {}
    counts = Counter()
    for path in sorted(paths):
        groups.setdefault(category(path), []).append(path)
        language = LANGUAGES.get(PurePosixPath(path.lower()).suffix)
        if language:
            counts[language] += 1
    findings = []
    for label, missing in CHECKS.items():
        matches = groups.get(label, [])
        findings.append(
            RepositoryFinding(
                category=label,
                status="present" if matches else "unknown" if partial else "missing",
                evidence=", ".join(matches[:3])
                or ("Incomplete tree" if partial else "No matching file"),
                paths=matches[:10],
                recommendation=guidance(label, matches, texts) if matches else missing,
            )
        )
    limits = list(warnings or [])
    if partial:
        limits.append("The tree is incomplete. Unseen checks are marked unknown.")
    report = RepositoryReport(
        snapshot_id=uuid.uuid4().hex,
        repository=repository,
        private=metadata.get("private", False),
        authenticated=authenticated,
        revision=revision,
        url=url,
        default_branch=metadata.get("default_branch"),
        description=metadata.get("description"),
        stars=metadata.get("stargazers_count", 0),
        language=metadata.get("language"),
        languages=dict(counts.most_common()),
        file_count=len(paths),
        file_map={k: v[:80] for k, v in groups.items()},
        indexed_files=sorted(texts),
        findings=findings,
        inspected_at=datetime.now(UTC),
        runs=runs or [],
        limitations=limits,
    )
    result = Snapshot(report, texts, workspace.get(), set(paths), modes or {}, blocked or set())
    with _lock:
        purge_snapshots()
        _cache[report.snapshot_id] = (time.monotonic(), result)
        owned = [key for key, (_, snap) in _cache.items() if snap.workspace == workspace.get()]
        for key in owned[:-6]:
            del _cache[key]
        while len(_cache) > 64:
            _cache.popitem(last=False)
    return result


def local_snapshot(directory: Path | None = None) -> Snapshot:
    """CLI only. Read the working directory explicitly selected by the caller."""
    import subprocess

    root = (directory or Path.cwd()).resolve()
    tracked = (
        subprocess.run(
            ["git", "ls-files", "-z"], cwd=root, check=True, timeout=15, capture_output=True
        )
        .stdout.decode("utf8")
        .split("\0")
    )
    paths = [p for p in tracked[:MAX_TREE] if p and allowed(p)]
    texts = {}
    for path in select_files(paths):
        file = root / path
        if file.is_file() and not file.is_symlink() and file.resolve().is_relative_to(root):
            with file.open("rb") as f:
                text = read_text(f.read(MAX_FILE + 1))
                if text:
                    texts[path] = text
    return folder_snapshot(root.name, texts, paths)


def folder_snapshot(name, texts, paths=None):
    digest = hashlib.sha256()
    for path, text in sorted(texts.items()):
        digest.update(path.encode() + b"\0" + text.encode() + b"\0")
    return assemble(name, digest.hexdigest(), paths or list(texts), texts)


async def fetch(client, url, limit=512000, **kwargs):
    async with client.stream("GET", url, **kwargs) as response:
        if response.status_code == 404:
            raise SourceError("Check the GitHub URL and repository permissions.", 404)
        if response.status_code == 401:
            raise SourceError("GitHub rejected the token. Reconnect in Settings.", 403)
        if response.status_code in {403, 429}:
            raise SourceError(
                "GitHub denied access or reached its rate limit. Check repository permissions, "
                "connect a GitHub account in Settings, or import a local checkout.",
                429,
            )
        if response.status_code == 409:
            raise SourceError("This repository has no commits yet.", 422)
        response.raise_for_status()
        data = bytearray()
        async for chunk in response.aiter_bytes(16384):
            data.extend(chunk)
            if len(data) > limit:
                raise SourceError("GitHub response exceeds the inspection limit.", 413)
        if kwargs.get("headers", {}).get("Accept") == "application/vnd.github.raw+json":
            return bytes(data)

        return json.loads(data)


async def revision_file(client, repo, sha, path, *, authenticated: bool):
    """Keep authenticated content on the API. Public raw reads never carry credentials."""
    encoded = quote(path, safe="/")
    headers = {"Accept": "application/vnd.github.raw+json"}
    if not authenticated:
        try:
            return await fetch(
                client,
                f"https://raw.githubusercontent.com/{repo}/{sha}/{encoded}",
                limit=MAX_FILE,
                headers=headers,
                timeout=5,
            )
        except (httpx.HTTPError, SourceError):
            # Some networks block the raw host but permit api.github.com.
            pass
    return await fetch(
        client,
        f"https://api.github.com/repos/{repo}/contents/{encoded}",
        limit=MAX_FILE,
        headers=headers,
        params={"ref": sha},
    )


async def workflows(client, base, web, branch, warnings):
    runs = []
    try:
        data = await fetch(client, base + "/actions/runs", params={"per_page": 8, "branch": branch})
        detailed = 0
        for item in data["workflow_runs"][:8]:
            run_id = int(item["id"])
            run = WorkflowRun(
                name=item["name"] or "Workflow",
                number=item["run_number"],
                status=item.get("conclusion") or item["status"],
                commit=item["head_sha"][:7],
                url=f"{web}/actions/runs/{run_id}",
                created_at=item["created_at"],
            )
            runs.append(run)
            if run.status in {"failure", "timed_out"} and detailed < 2:
                detailed += 1
                jobs = await fetch(client, f"{base}/actions/runs/{run_id}/jobs")
                for job in jobs["jobs"][:20]:
                    if job["conclusion"] in {"failure", "timed_out"}:
                        steps = [
                            s["name"]
                            for s in job.get("steps", [])
                            if s.get("conclusion") in {"failure", "timed_out"}
                        ]
                        run.failures.append(
                            job["name"] + " / " + (", ".join(steps) or job["conclusion"])
                        )
    except (httpx.HTTPError, SourceError, KeyError, TypeError, ValueError):
        warnings.append("Some GitHub Actions details were unavailable.")
    return runs


async def github_snapshot(url: str, index=True, access: str | None = None) -> Snapshot:
    owner, name = parse_github_url(url)
    settings = get_settings()
    headers = {"Accept": "application/vnd.github+json", "X-GitHub-Api-Version": "2022-11-28"}
    token = access or (settings.github_token if workspace.get() == "local" else None)
    if token:
        headers["Authorization"] = f"Bearer {token}"
    repo = f"{owner}/{name}"
    base = f"https://api.github.com/repos/{repo}"
    web = f"https://github.com/{repo}"
    warnings = []
    try:
        async with (
            asyncio.timeout(36) as deadline,
            httpx.AsyncClient(
                timeout=settings.request_timeout_seconds,
                headers=headers,
                follow_redirects=False,
                trust_env=False,
            ) as client,
        ):
            metadata = await fetch(client, base)
            if not access and (
                metadata.get("private") is not False
                or metadata.get("visibility", "public") != "public"
            ):
                raise SourceError(
                    "Connect GitHub and select your account to open a private repository.", 403
                )
            branch = metadata["default_branch"]
            commits = await fetch(client, base + "/commits", params={"sha": branch, "per_page": 1})
            sha = commits[0]["sha"]
            if not re.fullmatch("[0-9a-f]{40}", sha):
                raise SourceError("Invalid GitHub revision.")
            tree = await fetch(
                client, base + "/git/trees/" + sha, limit=12_000_000, params={"recursive": 1}
            )
            blobs = {
                row["path"]: row
                for row in tree["tree"]
                if row["type"] == "blob"
                and row["mode"] in {"100644", "100755"}
                and len(row["path"]) <= 500
            }
            paths = list(blobs)[:MAX_TREE]
            candidates = select_files([p for p in paths if 0 < blobs[p].get("size", 0) <= MAX_FILE])
            semaphore = asyncio.Semaphore(5)
            texts = {}
            runs = []

            async def download(path):
                async with semaphore:
                    try:
                        raw = await revision_file(
                            client, repo, sha, path, authenticated=bool(token)
                        )
                        if text := read_text(raw):
                            texts[path] = text
                    except (SourceError, httpx.HTTPError):
                        pass

            async def load_runs():
                runs.extend(await workflows(client, base, web, branch, warnings))

            # Optional workflow history and slow individual files should never
            # discard a valid tree and all the files that did arrive.
            try:
                budget = min(12, deadline.when() - asyncio.get_running_loop().time() - 1)
                async with asyncio.timeout(budget), asyncio.TaskGroup() as pending:
                    pending.create_task(load_runs())
                    if index:
                        for path in candidates:
                            pending.create_task(download(path))
            except TimeoutError:
                warnings.append("Some optional GitHub details timed out. Refresh to retry.")
            texts = {p: texts[p] for p in candidates if p in texts}
            if index and len(texts) < len(candidates):
                warnings.append("Some candidate files could not be read or were filtered out.")
            if not index:
                warnings.append("Source indexing is off. Answers and edits require indexed files.")
            return assemble(
                repo,
                sha,
                paths,
                texts,
                url=web,
                authenticated=bool(access),
                modes={p: blobs[p]["mode"] for p in paths},
                blocked={
                    row["path"].casefold()
                    for row in tree["tree"]
                    if row.get("mode") in {"120000", "160000"}
                },
                metadata=metadata,
                runs=runs,
                warnings=warnings,
                partial=tree.get("truncated") or len(blobs) > MAX_TREE,
            )
    except (TimeoutError, httpx.TimeoutException) as exc:
        raise SourceError("GitHub timed out. Try refreshing the repository.", 504) from exc
    except (httpx.HTTPError, IndexError, KeyError, TypeError, ValueError) as exc:
        raise SourceError(
            "Could not read the GitHub repository. Check the URL and connection."
        ) from exc


async def inspect_repository(url: str, index=True) -> RepositoryReport:
    return (await github_snapshot(url, index)).report
