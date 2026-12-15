"""User-approved local operations. No route in the web app imports this module."""

import io
import re
import subprocess
import tarfile
import tempfile
import uuid
from pathlib import Path

import typer

from app.changes import diff, fingerprint, safe_target
from app.db import init_db, record_inspection
from app.models import Proposal
from app.repository import SECRET, allowed, read_text


def git(*args):
    return (
        subprocess.run(
            ["git", "--literal-pathspecs", *args], capture_output=True, timeout=15, check=True
        )
        .stdout.decode("utf-8")
        .rstrip("\n")
    )


def require_root():
    if Path(git("rev-parse", "--show-toplevel")).resolve() != Path.cwd().resolve():
        raise ValueError("Run this command at the root of a trusted Git checkout.")


def tracked(path):
    safe_target(path)
    p = Path(path)
    if (
        p.resolve() != Path.cwd() / p
        or p.is_symlink()
        or not p.is_file()
        or p.stat().st_nlink != 1
        or p.stat().st_size > 49152
    ):
        raise ValueError("Only small regular tracked files in this checkout are supported.")
    if not git("ls-files", "--stage", "--", path).startswith(("100644 ", "100755 ")):
        raise ValueError("Only tracked source files can be edited.")
    return p


def apply_proposal(file: Path):
    require_root()
    if file.stat().st_size > 500000:
        raise ValueError("Proposal exceeds the size limit.")
    proposal = Proposal.model_validate_json(file.read_bytes())
    if git("status", "--porcelain", "--untracked-files=normal"):
        raise ValueError("Start with a clean checkout. Keep the proposal outside the repository.")
    target = tracked(proposal.path)
    data = target.read_bytes()
    original = read_text(data)
    if not original or fingerprint(original) != proposal.before_sha256:
        raise ValueError("The base file changed. Refresh the repository and regenerate the diff.")
    if not re.fullmatch(r"[0-9a-f]{40}|[0-9a-f]{64}", proposal.revision):
        raise ValueError("Invalid revision.")
    if len(proposal.revision) == 40 and git("rev-parse", "HEAD") != proposal.revision:
        raise ValueError("The checked-out commit does not match this proposal.")
    preview = diff(proposal.path, original, proposal.content)
    if preview != proposal.diff or re.search(
        r"[\x00-\x08\x0b-\x1f\u202a-\u202e\u2066-\u2069]", preview
    ):
        raise ValueError("Diff mismatch or unsafe control characters. Regenerate the proposal.")
    branch = "nexpilot/" + uuid.uuid4().hex[:10]
    typer.echo(preview)
    typer.confirm(f"Create {branch} and write this change without committing?", abort=True)
    if git("status", "--porcelain") or tracked(proposal.path).read_bytes() != data:
        raise ValueError("Checkout changed during review. Try again.")
    git("switch", "-c", branch)
    output = proposal.content.encode()
    if b"\r\n" in data:
        output = output.replace(b"\n", b"\r\n")
    with tempfile.NamedTemporaryFile(dir=target.parent, delete=False) as stream:
        temporary = Path(stream.name)
        stream.write(output)
    try:
        temporary.chmod(target.stat().st_mode)
        temporary.replace(target)
    finally:
        temporary.unlink(missing_ok=True)
    init_db()
    record_inspection("applied", f"{branch} / {proposal.path}")
    typer.echo(f"Updated {proposal.path} on {branch}. Review with git diff.")


def bundle():
    """Copy only a bounded selection of tracked text. Never mount the host or forward .env."""
    buf = io.BytesIO()
    with tarfile.open(mode="w", fileobj=buf) as archive:
        for path in git("ls-files", "-z").split("\0"):
            if not allowed(path) or not path:
                continue
            p = Path(path)
            if (
                p.resolve() != Path.cwd() / p
                or not p.is_file()
                or p.is_symlink()
                or p.stat().st_size > 49152
                or p.stat().st_nlink != 1
            ):
                continue
            data = p.read_bytes()
            if not read_text(data):
                continue
            info = tarfile.TarInfo(path)
            info.size = len(data)
            info.mode = 0o644
            archive.addfile(info, io.BytesIO(data))
            if buf.tell() > 8_000_000 or len(archive.members) > 500:
                raise ValueError("Check exceeds the 500 file or 8 MB limit.")
    return buf.getvalue()


RUNNER = """
import sys, tarfile, subprocess
with tarfile.open(mode='r|',fileobj=sys.stdin.buffer) as archive:
    archive.extractall('/work',filter='data')
command = (['python','-m','pytest','-q','-p','no:cacheprovider'] if sys.argv[1]=='test'
           else ['python','-m','ruff','check','--no-cache','.'])
p = subprocess.Popen(command, stdout=subprocess.PIPE, stderr=subprocess.STDOUT)
data = p.stdout.read(32768)
sys.stdout.buffer.write(data)
if p.stdout.read(1):
    p.kill()
    print('Output limit exceeded.')
    sys.exit(2)
sys.exit(p.wait())
"""


def check(kind: str):
    if kind not in {"test", "lint"}:
        raise ValueError("Choose test or lint.")
    require_root()
    payload = bundle()
    typer.confirm(
        f"Run {kind} in a disposable Docker container with tracked text files?", abort=True
    )
    name = "nexpilot-" + uuid.uuid4().hex
    args = [
        "docker",
        "run",
        "--rm",
        "-i",
        "--pull=never",
        "--name",
        name,
        "--network=none",
        "--read-only",
        "--memory=512m",
        "--cpus=1",
        "--pids-limit=64",
        "--cap-drop=ALL",
        "--security-opt=no-new-privileges",
        "--user=10001:10001",
        "--workdir=/work",
        "--tmpfs=/work:rw,noexec,nosuid,size=64m,mode=1777",
        "--tmpfs=/tmp:rw,noexec,nosuid,size=64m,mode=1777",
        "--entrypoint=python",
        "nexpilot-checks:local",
        "-I",
        "-c",
        RUNNER,
        kind,
    ]
    init_db()
    record_inspection("check", f"Started {kind} on {git('rev-parse', '--short', 'HEAD')}")
    try:
        # A file descriptor avoids accumulating arbitrary output in host memory.
        with tempfile.TemporaryFile() as output:
            result = subprocess.run(
                args,
                input=payload,
                stdout=output,
                stderr=subprocess.STDOUT,
                timeout=65,
                check=False,
            )
            output.seek(0)
            log = output.read(32768).decode(errors="replace")
        log = SECRET.sub("[redacted]", re.sub(r"[^\x20-\x7e\n\t]", "", log))
        typer.echo(log)
        code = result.returncode
    except (subprocess.TimeoutExpired, KeyboardInterrupt):
        subprocess.run(["docker", "rm", "-f", name], timeout=10, capture_output=True, check=False)
        code = 124
        log = "Check interrupted or timed out."
        typer.echo(log)
    record_inspection("result", f"{kind} exited {code} — {log.strip()[-400:]}")
    raise typer.Exit(code)
