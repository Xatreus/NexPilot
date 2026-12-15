# NexPilot

A local engineering and DevOps assistant for public GitHub projects. Explore a particular commit, ask questions with source references, plan a change, and review the patch before it touches a checkout.

![NexPilot overview with a source question, delivery checks and language breakdown](docs/overview.png)

## Quick start

Use Python 3.11 or newer. From the checkout, create an environment and install the project.

```sh
python -m venv .venv
```

Activate it with `.venv\Scripts\Activate.ps1` in PowerShell or `source .venv/bin/activate` on macOS or Linux, then run

```sh
python -m pip install -e ".[dev]"
nexpilot serve
```

Open [the workspace](http://127.0.0.1:8000) or [the API docs](http://127.0.0.1:8000/docs). NexPilot opens its own source as a working example. No GitHub token, Docker daemon or model key is needed for the dashboard. A wheel installation includes the application and static files. An editable checkout also exposes the project docs, workflow and tests in the example.

## Try a complete review

1. Select **How does CI work?**. Expand the cited workflow excerpt and follow its path into the file viewer.
2. Choose **Open repository** and supply a public URL such as `https://github.com/Xatreus/NexPilot`. The report maps the default branch at one commit. Its six delivery checks show file presence. Expand a row for paths, recommendations and configuration details.
3. Open **CI runs** for recent Actions results and failed jobs. Choose **Plan a fix** on a failure, or enter a task in **Planner**. Include constraints, check off steps and download the plan as Markdown.
4. In **File explorer**, filter paths and select an indexed file. Choose **Edit proposal**, edit the text and preview the diff. You can also request an exact replacement from a configured model.
5. Download the **Review bundle** to a location outside your target checkout. From the root of a clean, trusted Git checkout matching the inspected revision, run

```sh
nexpilot apply ../nexpilot.json
```

The CLI checks the tracked file, digest and diff. It displays the patch again and asks before creating a new `nexpilot/…` branch and changing that file. Inspect the uncommitted result with `git diff`. No commit, push or deployment happens automatically.

## Terminal

```sh
nexpilot inspect https://github.com/Xatreus/NexPilot
nexpilot ask "Where is activity stored?"
nexpilot ask "Which jobs run tests?" --repo https://github.com/Xatreus/NexPilot
nexpilot plan "Add API rate limiting and cover the window reset" --context "Keep anonymous reads"
nexpilot plan "Improve deployment checks" --repo https://github.com/Xatreus/NexPilot
nexpilot history
```

Omit the URL from `inspect` or `ask` to use the installed example. Add `--no-index` to a GitHub inspection to skip file contents. An unscoped `plan` uses just the task and constraints. `python -m app.cli` supports the same commands.

## Optional model assistance

Copy `.env.example` to `.env` in the directory where you run NexPilot. Keep credentials out of Git.

| Setting | Behavior |
| --- | --- |
| `GITHUB_TOKEN` | Optional read-only GitHub access for rate limits. Private repositories are rejected. |
| `OPENROUTER_API_KEY` and `OPENROUTER_MODEL` | Configure a chat model that supports JSON responses. Select a model and check its price before use. |
| `OPENROUTER_BASE_URL` | Defaults to the OpenRouter API. Use only a provider you trust. |
| `DATABASE_URL` | Defaults to `sqlite:///./data/nexpilot.db`. Use an absolute URL for shared CLI and dashboard history across directories. |
| `REQUEST_TIMEOUT_SECONDS` | Per-request timeout, default 12 seconds. |

Restart after configuration. Enable the provider in **Settings**, pass `--model` to `ask` or `plan`, or send `use_model: true` in the API. Local mode extracts relevant declarations, commands and passages and uses task-specific plans. Model mode sends task text and selected excerpts to the provider. A model edit sends the selected file. Invalid answers and plans fall back to local results. Invalid edits stop with an error.

## Isolated checks

Build the check image once from the trusted NexPilot checkout. Docker must be running in Linux container mode.

```sh
docker build -f Dockerfile.checks -t nexpilot-checks:local .
nexpilot check test
nexpilot check lint
```

Each invocation asks for confirmation. The runner sends a bounded copy of eligible tracked working files to a disposable network-disabled container. It runs pytest or Ruff with NexPilot's installed dependencies. There are no host mounts. The CLI records an outcome and a short filtered output tail in Activity. Git-dependent tests are skipped inside this image. Run the complete suite on your development machine.

The runner targets small Python projects. Untracked files, large files, binaries, some configuration and dependencies may be missing. Compare the result with your project's full CI before merging. Only run checks on code you trust.

## Web container

```sh
docker build -t nexpilot:local .
docker run --rm -p 127.0.0.1:8000:8000 -v nexpilot-data:/app/data nexpilot:local
```

The web image runs as an unprivileged user. It never needs a Docker socket. Use one process because the snapshot cache is in memory.

## API

All paths below start with `/api/v1`. Use JSON for POST requests. Interactive schemas and examples are available at [Swagger UI](http://127.0.0.1:8000/docs).

| Method | Path | Purpose |
| --- | --- | --- |
| GET | `/health` | Version and configured integrations |
| GET | `/repositories/example` | Open a local sample |
| POST | `/repositories/inspect` | Inspect `repository_url`, optionally set `index` to false |
| GET | `/repositories/{id}` | Reopen a snapshot |
| GET | `/repositories/{id}/source?path=…` | Read one indexed file |
| POST | `/ask` | Answer a `question` against a `snapshot_id` |
| POST | `/plans` | Plan a `task` with optional `context` and either `snapshot_id` or `repository_url` |
| POST | `/proposals` | Preview a `path` in a snapshot with edited `content` or a model `instruction` |
| GET, DELETE | `/history` | List or clear the local activity log |

## Development

```sh
python -m pytest -q
python -m ruff check .
python -m ruff format --check .
```

For operating limits, data handling and remaining gaps, see [Architecture](ARCHITECTURE.md), [Security](SECURITY.md) and [Roadmap](ROADMAP.md).
