# Security and privacy

Run NexPilot on loopback for a single trusted local user. The API has no user authentication or tenant isolation. Keep the Docker port bound to 127.0.0.1. Avoid exposing the service through a tunnel or public reverse proxy.

- GitHub access is read-only and limited to public repositories. Public source, descriptions, workflow steps, filenames and model output may contain misleading instructions. Treat them as untrusted data.
- File filters exclude hidden paths outside .github, common secret names, some credential patterns, large files and binaries. Filters can miss sensitive text. Use metadata-only inspection when appropriate. Never submit secrets.
- Model assistance is opt-in. Review your selected provider and its data policies. A model proposal sends the selected file. Treat generated plans and code as drafts.
- Activity can contain task text, questions, repository names, filenames and excerpts of check output. Clear it from Activity or DELETE /api/v1/history. Close the browser tab to discard its checklist and restart the server to clear snapshot memory.
- Only use the CLI from a trusted local checkout with trusted Git configuration, hooks, environment and Docker image. Inspect the proposed diff before accepting. A container reduces exposure and is unsuitable for adversarial code. Avoid mounting credentials or the host Docker socket.
- File presence and CI observations do not establish that software is safe or production-ready. NexPilot never provisions infrastructure or deploys a release.

## Reporting

Use GitHub private vulnerability reporting if available. Otherwise open a minimal issue requesting a private contact channel. Keep exploit details and sensitive material out of public discussions.
