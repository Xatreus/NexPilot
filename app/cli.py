"""Terminal interface to the same planner, retrieval and inspections as the dashboard."""

import asyncio
import subprocess
from functools import wraps
from pathlib import Path
from typing import Annotated

import typer

from app import terminal
from app.agent import ask as answer
from app.db import init_db, recent_inspections
from app.models import AskRequest, PlanRequest, ProviderId
from app.repository import SourceError, github_snapshot, local_snapshot
from app.services import create_plan

app = typer.Typer(no_args_is_help=True, help="NexPilot engineering and DevOps workspace")


def handle_errors(fn):
    @wraps(fn)
    def run(*args, **kwargs):
        try:
            return fn(*args, **kwargs)
        except (ValueError, SourceError, OSError, subprocess.SubprocessError) as exc:
            typer.echo(f"Unable to complete request. {exc}", err=True)
            raise typer.Exit(1) from exc

    return run


@app.command()
@handle_errors
def plan(
    task: str,
    repo: str | None = None,
    context: str | None = None,
    model: bool = False,
    provider: ProviderId = "openrouter",
):
    """Plan an engineering task. Use --repo with a public GitHub URL."""
    request = PlanRequest(
        task=task, repository_url=repo, context=context, use_model=model, provider=provider
    )
    typer.echo(asyncio.run(create_plan(request)).model_dump_json(indent=2))


@app.command()
@handle_errors
def inspect(repo: Annotated[str | None, typer.Argument()] = None, index: bool = True):
    """Inspect a public GitHub URL or the installed NexPilot example."""
    snap = asyncio.run(github_snapshot(repo, index)) if repo else local_snapshot()
    typer.echo(snap.report.model_dump_json(indent=2))


@app.command()
@handle_errors
def ask(
    question: str, repo: str | None = None, model: bool = False, provider: ProviderId = "openrouter"
):
    """Find a cited answer in the repository or the NexPilot example."""
    snap = asyncio.run(github_snapshot(repo)) if repo else local_snapshot()
    request = AskRequest(
        question=question, snapshot_id=snap.report.snapshot_id, use_model=model, provider=provider
    )
    typer.echo(asyncio.run(answer(request)).model_dump_json(indent=2))


@app.command()
@handle_errors
def apply(file: Path):
    """Verify a review bundle and ask before applying it to a new branch."""
    terminal.apply_proposal(file)


@app.command()
@handle_errors
def check(kind: Annotated[str, typer.Argument()] = "test"):
    """Approve an isolated test or lint check in Docker."""
    terminal.check(kind)


@app.command()
def history():
    """Show recent activity, including check outcomes."""
    init_db()
    for item in recent_inspections(30):
        typer.echo(f"{item.created_at}  {item.kind}  {item.subject}")


@app.command()
def serve(port: int = 8000):
    """Start the dashboard on loopback."""
    import uvicorn

    uvicorn.run("app.main:app", host="127.0.0.1", port=port)


if __name__ == "__main__":
    app()
