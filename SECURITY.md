# Security and privacy

Use the development server only on loopback on a trusted device. The [production profile](DEPLOYMENT.md) requires an HTTPS origin, a random workspace password and an independent Fernet encryption key. All logged-in clients share one owner's history, credentials and cache.

Provider keys are encrypted before they enter the database. In local mode the fallback key lives in data/provider.key. Protect the entire directory with local account permissions. Anyone with both the database and its key can recover credentials. Production requires the key from outside the database volume. Avoid sharing your environment or logging request bodies.

- GitHub access is read-only and limited to public repositories. Public source, descriptions, workflow steps, filenames and model output may contain misleading instructions. Treat them as untrusted data.
- File filters exclude hidden paths outside .github, common secret names, some credential patterns, large files and binaries. Filters can miss sensitive text. Use metadata-only inspection when appropriate. Never submit secrets.
- Model assistance is opt-in. Review your selected provider and its data policies. A model proposal sends the selected file. Treat generated plans and code as drafts.
- Activity can contain task text, questions, repository names, filenames and excerpts of check output. Clear it from Activity or DELETE /api/v1/history. Close the browser tab to discard its checklist and restart the server to clear snapshot memory.
- Only use the CLI from a trusted local checkout with trusted Git configuration, hooks, environment and Docker image. Inspect the proposed diff before accepting. A container reduces exposure and is unsuitable for adversarial code. Avoid mounting credentials or the host Docker socket.
- File presence and CI observations do not establish that software is safe or production-ready. NexPilot never provisions infrastructure or deploys a release.

## Reporting

Use GitHub private vulnerability reporting if available. Otherwise open a minimal issue requesting a private contact channel. Keep exploit details and sensitive material out of public discussions.
