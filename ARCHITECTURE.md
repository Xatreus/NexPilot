# NexPilot architecture

The dashboard and Typer CLI share Python services. FastAPI exposes repository operations, model requests, proposal previews, encrypted credential management and activity. Only separate terminal commands modify a checkout or invoke Docker.

The browser can submit a new provider key, replace it or remove it. Reads return provider metadata only. Stored keys use Fernet with a separate encryption key. The server maps a fixed provider ID to a model and destination. Connection tests use an isolated prompt. Production uses one authenticated owner and a trusted reverse proxy. See [Deployment](DEPLOYMENT.md).

## Repository snapshots

1. The inspector accepts public HTTPS GitHub repository roots. It requests metadata, checks visibility and resolves the default branch to a commit. Redirects are disabled.
2. The recursive tree supplies at most 25,000 regular file paths within a 12 MB response cap. The file explorer shows up to 80 paths per category. Missing checks become unknown when a tree is truncated.
3. The selection algorithm reserves a slot per category, then prioritizes READMEs, runbooks, workflows, manifests and application entry points. At most 18 eligible GitHub files of up to 48 KiB each are fetched at the resolved SHA, with four downloads in flight. The inspector has a 35-second total deadline.
4. A separate branch query retrieves up to eight Actions runs, including job and step information for up to two failures. Branch activity can advance after the inspected commit. Run links and commit IDs identify each observation.
5. The process keeps up to 12 snapshots. A snapshot becomes inaccessible after 30 minutes or eviction. Restarting the server clears the cache. Expired entries can remain in memory until lookup, eviction or shutdown. The local example comes from fixed paths in this distribution and uses a content fingerprint.

## Answers and plans

The local engine recognizes declarations such as API routes, workflow commands and Docker instructions. For other questions it searches overlapping 14-line passages with a stride of 10 lines. Ranking combines word rarity, engineering synonyms, path terms and declaration matches. Citations contain an excerpt, line range and a commit link when available.

The optional provider receives bounded evidence with numbered source IDs. NexPilot validates returned IDs, maps them to the original excerpts and falls back when a response is invalid. A valid citation cannot prove the model's interpretation. Local planning selects task-specific engineering decisions and verification steps, then incorporates paths, user constraints and CI failures. A model plan must contain implementation and test steps.

## Changes and checks

The editor supplies the proposed file or requests one unique exact replacement. Python generates a unified diff and a review bundle containing the original digest. The CLI recomputes the diff from the checked-out file and asks for approval. The file is replaced on a fresh branch. The user owns subsequent staging and publication.

The check runner accepts only test and lint. It packages eligible tracked text in a tar stream, capped at 500 files and approximately 8 MB. A non-root Docker process runs with a read-only root, temporary workspaces, no network or host mounts, dropped capabilities, one CPU, 512 MiB memory, a 64-process limit and a 65-second timeout. Check output is limited to 32 KiB. Activity records the exit code and up to 400 trailing characters.

## Persistence and recovery

SQLAlchemy stores event type, subject and time in the existing inspections table. The browser retains the current repository and most recent checklist in session storage. It does not persist file bodies in that checklist. The CLI uses the same database when launched with the same database URL.

### Incident recovery

If GitHub rejects requests, check the URL and rate limit. Retry with an optional read-only token or switch to the local example. For expired snapshots, download any pending edits before reloading. If the provider fails, disable model mode and inspect the cited excerpts. If a check fails, compare the included files and dependencies with the full CI environment. An approved edit remains uncommitted so you can review the diff and preserve any work before switching branches.
