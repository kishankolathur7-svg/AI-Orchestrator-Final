# AI Orchestrator hosted deployment

Deploy this repository as one Docker web service. Existing Neon PostgreSQL is external; no second database is required.

| Render setting | Value |
| --- | --- |
| Runtime | Docker |
| Dockerfile | ./Dockerfile |
| Docker build context | . |
| Health check | /healthz |
| Instances | 1 |
| Start command | Dockerfile CMD (leave override empty) |

Set private environment variables in the deployment dashboard, not in Git:

- `NEXUS_PUBLIC_ORIGIN`: actual HTTPS URL assigned to the service, with no path or trailing slash.
- `NEXUS_DEV_MODE=false`
- `DATABASE_URL`: Neon PostgreSQL URL, with `sslmode=verify-full&sslrootcert=/etc/ssl/certs/ca-certificates.crt`. Preserve other connection parameters. The Docker image installs the CA bundle. Standard Neon URLs using sslmode=require (or omitting sslmode) are upgraded in hosted production to verify-full and use the installed certifi CA bundle when no explicit certificate is configured. Do not copy a Windows certificate path. Other database hosts still require explicit verify-full configuration.
- `NEXUS_ENCRYPTION_KEY`: stable Fernet key matching existing encrypted credentials in this database. For a new disposable database only, generate a new key.
- `NEXUS_DATA_DIR=/data`
- `NEXUS_REMOTE_GPU_ENABLED=false`. Do not set local OpenVINO paths on the cloud host.

The host sets PORT; the image binds to all interfaces and honors PORT. Stop the local hosted server before using the same database in a cloud instance. Do not share the same database among simultaneous service instances.

**Free/demo hosting has ephemeral project storage**: Neon preserves database records but staged/generated files, applied projects and rollback data need a persistent volume. Use a separate demo database (or a database that has no valuable project records) for ephemeral hosting; do not use it as a durable production workspace. Export generated files promptly. A production service requires a writable persistent disk mounted at /data, exclusive access, backups of both storage and database, and a tested restore. It also requires end-to-end acceptance checks documented in DEPLOYMENT.md.

After deployment: check /healthz, sign in over HTTPS, test an intentionally small cloud inference, verify user quotas/admin, then verify workspace export and disk persistence. No API keys or database credentials should be published or printed.
