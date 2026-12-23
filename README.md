# NexPilot

Give NexPilot a GitHub repository or a project folder, then describe a change. The engineering agent reads source, prepares multi-file edits and checks the result. You decide whether to apply the files, export a patch or open a draft pull request.

![NexPilot task composer and project tools](docs/overview.png)

## What you can do

1. **Connect a project.** Import selected text files from a folder or open a GitHub repository. Configure private access in Settings.
2. **Ask about the code.** Ask codebase cites files and lines. Follow up in the same conversation when models switch. Ask Nex explains the interface without reading project files.
3. **Plan and review a change.** Describe your constraints. Inspect the steps, risks and acceptance criteria, then review the proposed diff and static checks. Run the full test suite in your project or CI.
4. **Deliver with approval.** Download a patch, approve folder writes in a supported browser or open a draft PR. Follow workflow links from CI runs and turn a failed job into a repair task.

Built-in tools cover source search, planning, syntax checks and standard CI and Docker generation. Custom AI tasks need a provider key. If models fail, planning falls back to local rules and shows a warning. The interactive planner gives model attempts a shared 36-second budget. Provider rate limits can temporarily pause requests for the affected key.

## Quick start with Docker

Use Docker Desktop or Docker Compose v2.24 or newer. In the repository root, copy `.env.example` to `.env` and edit it in VS Code. Leave keys blank for local tools. For AI mode, fill the keys you have and set the order in [provider settings](#provider-fallback). Never commit `.env`.

```sh
docker compose up --build
```

Open [NexPilot on this computer](http://127.0.0.1:8000). The default stack publishes one loopback port, keeps local data in a Docker volume and needs no certificate installation. Use `docker compose up -d --force-recreate` after changing keys. Stop it with `docker compose down`. On a shared device, set a random `WORKSPACE_PASSWORD` of at least 24 characters and sign in as `nexpilot`.

For the Dockerfile alone, run `docker build -t nexpilot .` and `docker run --rm --env-file .env -p 127.0.0.1:8000:8000 -v nexpilot-data:/app/data nexpilot`. Leave the internal port at 8000. The browser and API share the same origin.

**Upgrading a managed installation?** The HTTPS configuration moved to `compose.production.yaml`. Follow the [deployment guide](DEPLOYMENT.md) and keep your original project name and volumes.

## Python setup

Use Python 3.11 or newer. From the checkout, create an environment and install the project.

```sh
python -m venv .venv
```

Activate it with `.venv\Scripts\Activate.ps1` in PowerShell or `source .venv/bin/activate` on macOS or Linux, then run

```sh
python -m pip install -e ".[dev]"
nexpilot serve
```

Open [the workspace](http://127.0.0.1:8000) or [the API docs](http://127.0.0.1:8000/docs).

Click **Ask Nex** at the bottom right to explore the tools before you connect a project. Choose a suggested question or type your own. The guide links to relevant screens and cannot run tasks or modify files. It uses built-in help by default. With AI mode enabled, your provider can match typed questions to help topics. Only the question, previous topic identifier and help catalog go to the provider. The chat stays in this tab until you reload.

## Run a task

1. Click **Connect project**. Enter `owner/repository` or a GitHub URL. For private code, connect your personal token in **Settings** first. To use a folder, select it and review the file list before upload.
2. For a custom task, add your provider key in **Settings** and enable **AI mode**. Describe an outcome such as “Fix the rounding error in the invoice total and add a regression test.” Select **Run task**. Follow progress or cancel from **Tasks**.
3. Review the log, changed files and validation results. The agent can request more source at the pinned commit, check exact text matches and retry invalid edits. Static validation covers Python compilation, JSON, TOML, YAML, basic workflow structure and Dockerfile base images. Other text receives patch checks only.
4. For a folder, **Apply to folder** requires write permission in a compatible browser and the original contents must still match. Reconnect after writing. Alternatively download the patch, then run `git apply --check <patch>` and `git apply <patch>` from a matching checkout.
5. For GitHub, review and approve the draft PR. NexPilot checks the default branch tip, writes a new tree and commit, creates a `nexpilot/task-…` branch and opens a draft. Use **Refresh CI** to see Actions results for that commit. A failed PR request can leave a branch on GitHub. Inspect that branch before retrying.

**Set up CI**, **Containerize** and **Check code** run locally on the server without model requests. CI supports Python and npm projects with a lockfile. Container generation supports conventional Python entry points with requirements.txt or npm projects with a lockfile and start script. Review dependency, runtime and build assumptions before using the files.

**CI runs** reads the default branch. Send a failure to the agent or confirm a rerun of failed jobs. Check whether a workflow can deploy or consume billable minutes before approving. Grant only the repository permissions needed for each operation as described in [Security](SECURITY.md).

**Ask codebase** cites indexed source. **Planner** works with or without a connected project and exports a checklist or hands a plan to the agent. **Editor** previews a single-file edit and exports a CLI bundle. Save the bundle outside a clean checkout and run `nexpilot apply ../nexpilot.json` at its root. The CLI checks the source digest, displays the diff and asks before writing to a new local branch.

## Terminal

```sh
nexpilot inspect https://github.com/fastapi/fastapi
nexpilot ask "Where is activity stored?"
nexpilot ask "Which jobs run tests?" --repo https://github.com/fastapi/fastapi
nexpilot plan "Add API rate limiting and cover the window reset" --context "Keep anonymous reads"
nexpilot plan "Improve deployment checks" --repo https://github.com/fastapi/fastapi
nexpilot history
```

Omit the URL from `inspect` or `ask` to use tracked files in the current Git checkout. Use `--no-index` to inspect GitHub metadata only. An unscoped `plan` uses just the task and constraints.

## AI mode

Go to **Settings**, choose a provider, enter a key and optionally test the connection. Cloudflare also needs its account ID. A connection test sends only a fixed prompt. Save to enable AI mode for the tab. Switch back to local mode at any time. Saved credentials are encrypted server-side. Removing a saved key leaves any server-managed credential intact.

| Provider | CLI identifier | Model | Provider terms |
| --- | --- | --- | --- |
| Google Gemini | `gemini` | `gemini-3.5-flash-lite` | [Pricing and eligibility](https://ai.google.dev/gemini-api/docs/pricing) |
| Groq | `groq` | `openai/gpt-oss-120b` | [Plan limits](https://console.groq.com/docs/rate-limits) |
| Z.ai | `zai` | `glm-4.5-flash` | [API pricing](https://docs.z.ai/guides/overview/pricing) |
| NVIDIA | `nvidia` | `poolside/laguna-xs-2.1` | [NVIDIA model catalog](https://build.nvidia.com/) |
| Cloudflare Workers AI | `cloudflare` | `@cf/google/gemma-4-26b-a4b-it` | [Daily allowance](https://developers.cloudflare.com/workers-ai/platform/pricing/) |
| OpenRouter | `openrouter` | `openrouter/free` | [Model routing](https://openrouter.ai/openrouter/free) |

### Provider fallback

The five provider keys in `.env` are `GROQ_API_KEY`, `GEMINI_API_KEY`, `ZAI_API_KEY`, `NVIDIA_API_KEY` and `CLOUDFLARE_API_KEY`. Cloudflare also requires `CLOUDFLARE_ACCOUNT_ID`. Check the linked terms for quotas, availability and billing. An encrypted key saved in Settings takes precedence over an environment key. Only the operator can use environment keys.

The selected provider goes first. By default, `AI_FALLBACK_ORDER=groq,gemini,zai,nvidia,cloudflare` tries the remaining configured providers in that order. OpenRouter is optional. Remove any provider you do not want as a backup or set `AI_FALLBACK_ORDER=off`. The template sets `ADMIN_DEFAULT_PROVIDER=groq`. If that key is missing, the first configured backup is selected. Leave the default blank for manual AI activation.

In AI mode a failure can send the same task, selected files, prior read and edit steps, checks and CI evidence to the next configured provider. A working backup stays active through the job. Connection tests only contact the provider being tested. If every provider fails, questions and plans can still use local processing. Agent and editor requests stop for review. No remote write is replayed.

Use `nexpilot ask "How does CI work?" --model --provider groq` or add `--model --provider gemini` to a plan. The CLI must use the same database and encryption key as the dashboard. API requests use `use_model: true` and the optional `provider` identifier. Model edit requests pass an instruction and a provider.

Copy .env.example to .env for server settings. GITHUB_TOKEN is optional for operator public repository reads. The existing OPENROUTER_API_KEY, OPENROUTER_MODEL and OPENROUTER_BASE_URL settings supply an operator fallback when no OpenRouter key is saved in Settings. The default database is sqlite:///./data/nexpilot.db. Use an absolute DATABASE_URL when running from different directories.

## Production deployment

Use the [HTTPS deployment guide](DEPLOYMENT.md) to set up the administrator and issue a separate workspace key for each user. For a [private installation on one computer](DEPLOYMENT.md#private-installation-on-one-computer), use the default loopback stack. The development server is for a single trusted device. Project snapshots and jobs are temporary and require a single server process. Run the target project's actual tests before merging.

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
| GET | `/workspace` | Current workspace and permissions |
| GET, POST, DELETE | `/members`, `/members/{id}` | Manage individual workspace keys as the operator |
| POST | `/repositories/folder` | Upload a name and map of relative paths to UTF-8 text |
| GET, POST, DELETE | `/settings/github` | Check, verify and save, or disconnect a GitHub token |
| GET, POST, DELETE | `/settings/providers`, `/settings/providers/{id}` | List choices, save or remove keys |
| POST | `/settings/providers/{id}/test` | Test a candidate or stored provider key |
| GET, POST | `/jobs` | List recent tasks or start a run with `snapshot_id`, `task`, `tool` and optional `provider` |
| GET | `/jobs/{id}` | Poll status, events, checks, changes and approval digest |
| POST | `/jobs/{id}/cancel` | Stop a running task |
| POST | `/jobs/{id}/publish` | Approve a GitHub draft PR with `confirm` and the reviewed `digest` |
| GET | `/jobs/{id}/ci` | Load GitHub Actions results for the published commit |
| POST | `/ci/retry` | Request failed jobs again using `snapshot_id`, `run_id` and `confirm` |
| POST | `/repositories/inspect` | Inspect `repository_url`, with optional `index` and `authenticated` |
| GET | `/repositories/{id}` | Reopen a snapshot |
| GET | `/repositories/{id}/source?path=…` | Read one indexed file |
| POST | `/guide` | Ask a product question with optional `previous` topic and `provider` |
| POST | `/ask` | Answer a `question` against a `snapshot_id` |
| POST | `/plans` | Plan a `task` with optional `context` and either `snapshot_id` or `repository_url` |
| POST | `/proposals` | Preview a `path` in a snapshot with edited `content` or a model `instruction` |
| GET, DELETE | `/history` | List or clear the workspace activity log |

## Development

```sh
python -m pytest -q
python -m ruff check .
python -m ruff format --check .
```

Run the browser checks against a temporary workspace and sample project.

```sh
python -m pip install 'playwright>=1.50,<2'
python -m playwright install chromium --only-shell
python tests/browser_smoke.py
```

For operating limits, data handling and remaining gaps, see [Architecture](ARCHITECTURE.md), [Security](SECURITY.md) and [Roadmap](ROADMAP.md).

## Follow-up questions

**Ask codebase** keeps up to four successful exchanges for the same workspace, snapshot and local or AI mode. The application supplies the same recent context to each configured AI attempt, including backups. Earlier answers help interpret a question. Current sources remain authoritative. The snapshot itself expires after 30 minutes. Clearing Activity clears the workspace’s chat memory too. Agent jobs keep their existing task, selected sources, step history and validation feedback across retries.

The web interface enables follow-ups automatically. Choose **New chat** to forget the current conversation. For `POST /api/v1/ask`, add `"remember": true` to start and send the returned `conversation_id` with later questions. Omit both fields for an independent request. To forget, POST `{"conversation_id":"<id>"}` to `/api/v1/repositories/{snapshot_id}/forget`. A missing, expired, out-of-scope or concurrently modified chat returns 409. Start fresh without the ID.

History is kept in server memory, capped at 4,000 characters total with up to 600 per question and 900 per answer. It expires after 30 minutes of inactivity and can be evicted earlier under load. Restarting the process clears it. Use one worker or sticky sessions when using follow-ups. Any selected AI provider may receive prior questions and answers. Only enable providers approved for this data.
