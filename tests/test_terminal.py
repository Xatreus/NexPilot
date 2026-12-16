"""Command parsing, real Git review behavior and restricted test runner options."""

import io
import json
import shutil
import subprocess
import tarfile
from unittest.mock import Mock

import pytest
from typer.testing import CliRunner

from app import terminal
from app.changes import diff, fingerprint
from app.cli import app
from app.models import Proposal
from app.repository import SourceError

runner = CliRunner()


def test_public_cli():
    result = runner.invoke(app, ["plan", "Add API key authentication"])
    assert result.exit_code == 0
    assert "401" in json.loads(result.stdout)["steps"][1]["details"]
    result = runner.invoke(app, ["ask", "Where are the API routes?"])
    assert result.exit_code == 0
    assert "app/api.py" in json.loads(result.stdout)["answer"]
    result = runner.invoke(app, ["inspect"])
    assert {"app/main.py", "tests/test_production.py"} <= set(
        json.loads(result.stdout)["indexed_files"]
    )


@pytest.mark.parametrize(
    "path",
    [
        "../test.py",
        "unsafe\\file.py",
        "/file.py",
        ".git/config.py",
        "COM1.py",
        "ignored/.env",
        "config/private.yaml",
        "./x.py",
    ],
)
def test_reject_unsafe_targets(path):
    with pytest.raises(SourceError):
        diff(path, "before", "after")


@pytest.fixture
def checkout(tmp_path, monkeypatch):
    if not shutil.which("git"):
        pytest.skip("Git is not part of the isolated check image")
    repo = tmp_path / "project"
    repo.mkdir()
    monkeypatch.chdir(repo)
    terminal.git("init", "-b", "main")
    target = repo / "main.py"
    target.write_bytes(b"print('before')\n")
    (repo / ".env").write_text("never include")
    terminal.git("add", ".")
    terminal.git(
        "-c", "user.name=Test", "-c", "user.email=test@example.invalid", "commit", "-m", "fixture"
    )
    before = target.read_text()
    after = "print('after')\n"
    proposal = Proposal(
        repository="demo/demo",
        revision=terminal.git("rev-parse", "HEAD"),
        path="main.py",
        before_sha256=fingerprint(before),
        content=after,
        diff=diff("main.py", before, after),
    )
    bundle = tmp_path / "proposal.json"
    bundle.write_text(proposal.model_dump_json())
    return target, bundle, proposal


def test_git_apply_requires_review(checkout):
    target, bundle, proposal = checkout
    result = runner.invoke(app, ["apply", str(bundle)], input="n\n")
    assert result.exit_code != 0
    assert terminal.git("branch", "--show-current") == "main"
    assert "before" in target.read_text()
    result = runner.invoke(app, ["apply", str(bundle)], input="y\n")
    assert result.exit_code == 0, result.output
    assert terminal.git("branch", "--show-current").startswith("nexpilot/")
    assert target.read_text() == proposal.content
    assert terminal.git("rev-parse", "HEAD") == proposal.revision
    with tarfile.open(fileobj=io.BytesIO(terminal.bundle())) as archive:
        assert archive.getnames() == ["main.py"]


@pytest.mark.parametrize("field", ["diff", "before_sha256", "revision"])
def test_tampered_or_stale_bundle(checkout, field):
    target, bundle, proposal = checkout
    setattr(proposal, field, "0" * len(getattr(proposal, field)))
    bundle.write_text(proposal.model_dump_json())
    result = runner.invoke(app, ["apply", str(bundle)], input="y\n")
    assert result.exit_code != 0
    assert terminal.git("branch", "--show-current") == "main"
    assert "before" in target.read_text()


def test_checks_require_consent_and_have_no_host_mount(monkeypatch):
    monkeypatch.setattr(terminal, "require_root", lambda: None)
    monkeypatch.setattr(terminal, "bundle", lambda: b"source")
    monkeypatch.setattr(terminal, "git", lambda *args: "abc")
    execute = Mock(return_value=subprocess.CompletedProcess([], 0))
    monkeypatch.setattr(terminal.subprocess, "run", execute)
    assert runner.invoke(app, ["check", "test"], input="n\n").exit_code != 0
    assert runner.invoke(app, ["check", "shell"], input="y\n").exit_code != 0
    execute.assert_not_called()
    assert runner.invoke(app, ["check", "lint"], input="y\n").exit_code == 0
    args = execute.call_args.args[0]
    assert {"--network=none", "--read-only", "--cap-drop=ALL", "--memory=512m"} <= set(args)
    assert not {"-v", "--mount", "--privileged"} & set(args)
    assert execute.call_args.kwargs["timeout"] == 65
