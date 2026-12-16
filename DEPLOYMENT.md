# Operate NexPilot as a private workspace

This profile serves one owner using one application process, a persistent SQLite volume and an HTTPS gateway. Every authenticated request has access to the same snapshots, history and provider settings. For separate owners, deploy separate instances with independent credentials, networks and storage.

## Before starting

Use a dedicated Docker host with Compose, DNS for your hostname, and ports 80 and 443 available to Caddy. Keep the application port private. The supplied bridge uses 172.29.76.0/24. If this overlaps another network, update both the gateway address and FORWARDED_ALLOW_IPS together.

1. Set NEXPILOT_HOST to just your hostname. Use a protected deployment environment or a restricted .env file outside source control.
2. Generate independent values using the following commands in your installed Python environment. Keep the first value as WORKSPACE_PASSWORD and the second as ENCRYPTION_KEY. Store them in your secret manager. Avoid CI logs and shared terminal sessions.

```sh
python -c "import secrets; print(secrets.token_urlsafe(36))"
python -c "from cryptography.fernet import Fernet; print(Fernet.generate_key().decode())"
```

3. Run `docker compose config --quiet` then `docker compose up -d --build`. Inspect `docker compose ps` and `docker compose logs --tail 50`. The gateway handles TLS. The application checks the external origin and accepts forwarded scheme headers only from the gateway.
4. Open your HTTPS site, sign in as `nexpilot` with WORKSPACE_PASSWORD, and configure keys in Settings. API clients can send the workspace password as a bearer credential over HTTPS. Keep provider keys separate. A provider can bill requests depending on your account.
5. Confirm unauthenticated requests to the home page and API return 401. The public `/livez` process probe and `/readyz` storage probe return only minimal status. Set monitoring alerts on readiness failures, persistent 5xx responses, disk usage and certificate errors.

## Maintenance and recovery

Default limits are 120 API calls, 30 POST requests, and eight connection checks per minute across the workspace. Six POST operations can run concurrently. History retains the latest 500 events. Set REQUEST_LIMIT and HISTORY_LIMIT in the service environment to adjust the overall API and history limits.

Back up the appdata volume consistently while the application is stopped, and back up ENCRYPTION_KEY separately. Test restoring both in a private environment. If the key is lost, remove the inaccessible credentials and enter new keys. Revoke compromised keys at the provider. To rotate encryption keys, remove saved credentials before replacing the encryption key and restart with the new value. Then re-enter and test the provider keys.

For upgrades, preserve a snapshot of the volume and the previous image. Rebuild, check health, then test sign-in, a local question and provider connectivity. Roll back by restoring the previous image and matching volume. Avoid deleting volumes when stopping the stack. Review provider terms, quotas and data handling before sending repository content. Run checks only on a trusted developer machine, separate from this service. Never mount the Docker socket into the web container.
