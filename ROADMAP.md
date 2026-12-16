# NexPilot roadmap

## Available in 0.6

- Manage encrypted provider credentials and test connections in Settings.
- Run one private workspace behind an HTTPS gateway with authentication, limits and readiness checks.

- Inspect public GitHub projects at a fixed revision, map source and delivery files, and review bounded workflow history.
- Ask questions with local retrieval and optional model synthesis. Follow citations into the source.
- Turn tasks and failed jobs into implementation checklists with risks, assumptions, verification steps and Markdown export.
- Preview a one-file edit or model suggestion. Approve the reviewed bundle in a clean checkout on a new branch.
- Run pytest or Ruff in a restricted Docker container and retain local activity.
- Exercise the CLI, API, file filters, citation selection, model failures, patch review and Git behavior with offline tests.

## Remaining work

- Multi-file patch sets and conflict resolution.
- Larger repositories, broader framework support, measured semantic search and additional retrieval evaluation datasets.
- Additional isolated runtime profiles and richer test artifacts.
- Incident timelines combining multiple providers. Current timelines cover GitHub Actions on one branch.
- Authenticated multi-user access, private repositories and credential management.
- Separately authorized deployment integrations with explicit approvals and rollback verification.

Future releases should retain bounded reads, reproducible evaluations, clear failure states and a review step before writes.
