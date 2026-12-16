# Operate a managed NexPilot service

Use one application process, a persistent SQLite volume and the HTTPS gateway. Each user has an individual workspace with separate activity, GitHub connection, model keys, tasks and project snapshots. The host administrator controls the database and encryption key. Use a trusted host and grant access by invitation.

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

## Private installation on one computer

For local access, set `NEXPILOT_HOST=localhost:8443` in a restricted environment file outside the checkout. Use independent credentials as above. Include both Compose files on every deployment. The second file replaces the public port mappings with one loopback port. The named project keeps the same application and certificate volumes across rebuilds.

```sh
docker compose -p nexpilot-private --env-file /path/to/private.env -f compose.yaml -f compose.private.yaml config --quiet
docker compose -p nexpilot-private --env-file /path/to/private.env -f compose.yaml -f compose.private.yaml up -d --build --wait
docker compose -p nexpilot-private --env-file /path/to/private.env -f compose.yaml -f compose.private.yaml ps
```

Check that only `127.0.0.1:8443` is published. Caddy issues a local certificate. Obtain its public root from `/data/caddy/pki/authorities/local/root.crt` inside the gateway container and verify the fingerprint before trusting it. Trusting the root applies to every certificate that authority issues. Protect its private key in the gateway data volume. Verify `https://localhost:8443/readyz` with that root, then sign in at [the workspace](https://localhost:8443). The containers restart with Docker unless explicitly stopped.

The administrator can optionally set `ADMIN_DEFAULT_PROVIDER` in the deployment environment to a configured provider ID, such as `groq`. With a saved key this starts new administrator tabs in AI mode. Requests in AI mode can send project data to that provider. Switching to local mode persists for the tab. Leave the variable empty to require manual selection. Member accounts always select their own provider.

## Provision a user

1. Sign in as the administrator and open **Settings → Manage users**. Create a key for the user, copy the password while it is visible and send it over a private channel.
2. The user signs in with username `nexpilot` and that individual password. They connect their own projects and configure their own keys. API clients can use that password as a bearer token.
3. Verify isolation in a separate browser profile. The new user should see no connected project, credentials or tasks from another workspace. Browser HTTP Basic authentication can persist until the browser session ends. Use separate profiles on shared machines.
4. Revoke a lost password in **Manage users**. Revocation blocks future access. It does not erase activity, cancel remote workflows or revoke third-party keys. Issue a new workspace and revoke any exposed tokens at their providers.

Test with a disposable project before onboarding users. Verify a folder upload, a generated CI diff, a provider connection, a private read, a reviewed draft PR and its resulting checks. Keep the service at one worker and one replica. Restarts discard in-memory runs, snapshots and pending changes. Export important patches first.

## Maintenance and recovery

Default limits are 120 API calls, 30 POST requests, and eight connection checks per minute per user. Six POST requests can run concurrently. The background agent accepts two active tasks per user and eight globally. History retains the latest 500 events per user. Set REQUEST_LIMIT and HISTORY_LIMIT in the service environment to adjust the overall API and history limits.

Back up the appdata volume consistently while the application is stopped, and back up ENCRYPTION_KEY separately. Test restoring both in a private environment. If the key is lost, remove the inaccessible credentials and enter new keys. Revoke compromised keys at the provider. To rotate encryption keys, remove saved credentials before replacing the encryption key and restart with the new value. Then re-enter and test the provider keys.

The workspace activity table starts empty on upgrade from the single-user release. The old activity table stays in the database and existing operator credentials stay with the administrator. For upgrades, preserve a snapshot of the volume and the previous image. Rebuild, check health, then test sign-in, a local question and provider connectivity. Roll back by restoring the previous image and matching volume. Avoid deleting volumes when stopping the stack. Review provider terms, quotas and data handling before sending repository content. Run checks only on a trusted developer machine, separate from this service. Never mount the Docker socket into the web container.
