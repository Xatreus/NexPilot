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
2. Choose **Open repository** and supply a public URL such as `https://github.com/fastapi/fastapi`. The report maps the default branch at one commit. Its six delivery checks show file presence. Expand a row for paths, recommendations and configuration details.
3. Open **CI runs** for recent Actions results and failed jobs. Choose **Plan a fix** on a failure, or enter a task in **Planner**. Include constraints, check off steps and download the plan as Markdown.
4. In **File explorer**, filter paths and select an indexed file. Choose **Edit proposal**, edit the text and preview the diff. You can also request an exact replacement from a configured model.
5. Download the **Review bundle** to a location outside your target checkout. From the root of a clean, trusted Git checkout matching the inspected revision, run

```sh
nexpilot apply ../nexpilot.json
```

The CLI checks the tracked file, digest and diff. It displays the patch again and asks before creating a new `nexpilot/…` branch and changing that file. Inspect the uncommitted result with `git diff`. No commit, push or deployment happens automatically.

## Terminal

```sh
nexpilot inspect https://github.com/fastapi/fastapi
nexpilot ask "Where is activity stored?"
nexpilot ask "Which jobs run tests?" --repo https://github.com/fastapi/fastapi
nexpilot plan "Add API rate limiting and cover the window reset" --context "Keep anonymous reads"
nexpilot plan "Improve deployment checks" --repo https://github.com/fastapi/fastapi
nexpilot history
```

Omit the URL from `inspect` or `ask` to use the installed example. Add `--no-index` to a GitHub inspection to skip file contents. An unscoped `plan` uses just the task and constraints. `python -m app.cli` supports the same commands.

## AI mode

Go to **Settings**, choose a provider, enter a key and optionally test the connection. Cloudflare also needs its account ID. A connection test sends only a fixed prompt. Save to enable AI mode for the tab. Switch back to local mode at any time. Saved credentials are encrypted server-side. Removing a saved key leaves any server-managed credential intact.

| Provider | CLI identifier | Model | Provider terms |
| --- | --- | --- | --- |
| Google Gemini | `gemini` | `gemini-4-hydrogen` | [Pricing and eligibility](https://ai.google.dev/gemini-api/docs/pricing) |
| Groq | `groq` | `openai/gpt-oss-120b` | [Plan limits](https://console.groq.com/docs/rate-limits) |
| Z.ai | `zai` | `glm-4.7-flash` | [API pricing](https://docs.z.ai/guides/overview/pricing) |
| NVIDIA | `nvidia` | `meta/llama-3.3-70b-instruct` | [Endpoint terms](https://build.nvidia.com/meta/llama-3_3-70b-instruct) |
| Cloudflare Workers AI | `cloudflare` | `@cf/google/gemma-4-26b-a4b-it` | [Daily allowance](https://developers.cloudflare.com/workers-ai/platform/pricing/) |
| OpenRouter | `openrouter` | `openrouter/free` | [Model routing](https://openrouter.ai/openrouter/free) |

Eligibility, usage limits and permitted uses depend on your account and region. Confirm provider terms before production use. AI mode sends your task and selected evidence to the chosen provider. An edit sends the selected file. A provider failure falls back to local answers and plans. Edits fail closed. NexPilot never sends a failed request to another provider.

Use `nexpilot ask "How does CI work?" --model --provider groq` or add `--model --provider gemini` to a plan. The CLI must use the same database and encryption key as the dashboard. API requests use `use_model: true` and the optional `provider` identifier. Model edit requests pass an instruction and a provider.

Copy .env.example to .env for server settings. GITHUB_TOKEN is optional for public repository reads. The existing OPENROUTER_API_KEY, OPENROUTER_MODEL and OPENROUTER_BASE_URL settings supply a fallback when no OpenRouter key is saved in Settings. The default database is sqlite:///./data/nexpilot.db. Use an absolute DATABASE_URL when running from different directories.

## Production deployment

Follow [the deployment guide](DEPLOYMENT.md) for the authenticated, single-owner Docker Compose profile with an HTTPS gateway. The default development server below is local only.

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
