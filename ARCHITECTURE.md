# Architecture

NexPilot runs as one FastAPI process serving the browser, HTTP API and task queue. SQLAlchemy stores activity, invitation digests and encrypted credentials. The browser starts with no project. There is no HTTP route that enumerates the server checkout.

## Workspaces

`app/main.py` checks the request origin, host, body size and rate limits. `app/access.py` resolves the operator or a member's password and binds an internal workspace ID to the request. This context also follows asynchronous task execution. Reads of snapshots and tasks check the owner. Database queries scope activity and keys to that workspace. Decryption verifies the embedded credential ID. Environment credentials belong to the operator.

## Project input

- A GitHub inspection pins the default branch to a commit, retrieves a bounded tree and reads up to 18 small files. The agent can fetch further eligible text from that same commit up to 48 indexed files. Public reads use GitHub's API. Private reads require the user's connection.
- Folder upload includes up to 150 selected text files, 48 KiB each and a total JSON body under 2 MB. A digest of paths and contents identifies the upload. The browser holds any local file handle. The server receives no filesystem access.
- The terminal works with tracked files in the current Git checkout. Git and Docker operations are local CLI features.

## Agent and validation

`POST /api/v1/jobs` returns a task ID. `app/jobs.py` accepts a model task or a built-in tool. The model sees a bounded project catalog, CI failure context and selected sources. Its structured responses request reads or propose exact replacements and new files. The server validates the paths, originals, resulting contents, syntax where supported and unified patches. Validation errors return to the active provider for repair. If a model call fails, the next configured provider receives the same evidence and validation state. Failed providers are skipped for the rest of the job. Runs stop after six decision rounds or 140 seconds. Each change set covers at most six files and 160 KB. A failed task cannot publish changes.

The browser polls for progress. Local changes require explicit approval and a fresh content hash check before each write. Writes span individual files, so an interruption may leave a partial result. A GitHub approval includes a digest of the reviewed patch and revision. `app/integrations.py` checks the base, creates a tree, commit and fresh branch, verifies the branch head and requests a draft PR. Workflow status is queried by commit. CI retries require separate confirmation and a fresh run check.

## Retention and scaling

In-memory snapshots and runs are available for up to 30 minutes. Cache pressure can evict them sooner. The caches hold six snapshots and 18 runs per workspace, with global limits of 64 snapshots and 128 runs. Source and pending changes are excluded from the activity table. The browser uses session storage for the current snapshot ID, checklist, selected provider ID and last task ID.

A restart discards the caches and stops local background work. Use one process per deployment. Multiple replicas would require shared snapshot storage, distributed admission control, a durable job queue and coordination for publication.
