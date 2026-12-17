# Security and privacy

Use development mode on a trusted loopback device. The [managed profile](DEPLOYMENT.md) requires an HTTPS origin, a random administrator password and a separate Fernet key. Issue a unique access key to each member. Keep the server, backups, proxy and operators within your trust boundary.

## Credentials and source

- Provider and GitHub keys are encrypted in the database. Local mode can create `data/provider.key`. Anyone with both the database and encryption key can decrypt stored credentials. Protect both and keep request bodies and authorization headers out of logs.
- Use fine-grained, expiring GitHub tokens scoped to the project. Use Contents read for private inspection and Actions read for workflow details. Draft PRs require Contents and Pull requests write. Workflow changes can require Workflows write. Failed-job retries require Actions write.
- Review folder selections before upload. Filters exclude common secret names, some credential patterns, oversized content and binaries. They can miss sensitive text. Never submit credentials in tasks, questions or code.
- AI mode sends task text, project paths, selected source and relevant workflow failures to the selected service and, on failure, configured backups in the same workspace. Review the backup list in Settings before sending code and check each provider’s terms and account charges. Set `AI_FALLBACK_ORDER=off` to restrict each request to the selected provider. Treat repository text, workflow data and generated output as untrusted. Inspect patches for unwanted changes, including workflow permissions and data access.
- Activity includes task titles, questions, repository names and some local check output. Clear it from Activity or `DELETE /api/v1/history`. This leaves temporary jobs, snapshots, credentials and remote changes intact. Remove saved keys separately in Settings. Close the browser session to clear tab state.

## Execution and approval

The web agent prepares text edits and performs static checks. Approving a folder write can modify multiple local files. Start from a clean checkout or backup. Approving publication creates a new branch and draft PR. Branch pushes and PRs can trigger workflows with access to deployment environments. Retrying failed jobs can repeat side effects. Inspect the repository's workflows, required reviews and environment protections first.

Only use the CLI from a trusted checkout with trusted Git configuration, hooks and Docker image. The isolated runner is intended for trusted small Python projects. Never expose the host Docker socket to the web service. Review the actual test results before merging.

## Reporting

Use GitHub private vulnerability reporting if available. Otherwise open a minimal issue requesting a private contact. Keep secrets, private source and sensitive logs out of public issues.
