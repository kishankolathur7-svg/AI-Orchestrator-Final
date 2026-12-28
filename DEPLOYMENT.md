# AI Orchestrator — hosted deployment guide

This archive is a complete consolidated source package for the authenticated engineering workspace. It retains the original personal/local mode and the private hosted deployment. The product name is **AI Orchestrator**; internal `nexus` modules and existing PostgreSQL schema names deliberately remain unchanged for data compatibility.

## Upgrade your existing installation without losing data

1. Stop the old server with Ctrl+C. Do not run old and new servers simultaneously against the same database or workspace directory.
2. Back up your existing source folder, `.env`, `.env.production`, encryption key, persistent `hosted-data` (or configured data directory), and Neon database. Keep them private.
3. Extract the archive into a temporary folder. Copy the new source files over your existing project folder (replace code only). Do not overwrite your populated environment files or data directory. If using a new folder, copy or point to the same persistent data directory. PostgreSQL contains work records, but approved source files, checkpoints and rollback data remain on disk.
4. Install the upgraded Python dependencies in VS Code. Python 3.12 recommended.

```powershell
python -m pip install -r requirements.txt
```

5. Verify Neon and promote your existing account:

```powershell
python hosted_cli.py check
python hosted_cli.py promote venkey
python hosted_cli.py serve
```

The promote command is a local/operator-only action. Substitute the actual account username if different. It upgrades the role without changing the user ID, encrypted keys or workspace, and revokes old sessions so you sign in again. Existing accounts are migrated as regular users first, not automatically trusted as administrators. If you do not yet have an account, use `python hosted_cli.py create-admin venkey` instead and enter a password privately. Use `python hosted_cli.py create USERNAME` for regular operator-created accounts.

Open http://127.0.0.1:8000, sign in, then use the **Admin** link or http://127.0.0.1:8000/admin. Regular accounts cannot access that page or its APIs.

## Local hosted configuration (Windows)

Create `.env.production` from `.env.production.example` if it does not exist. Keep the same stable encryption key when upgrading. Example (no real credentials):
```env
NEXUS_PUBLIC_ORIGIN=http://127.0.0.1:8000
NEXUS_DEV_MODE=true
NEXUS_DATA_DIR=hosted-data
PORT=8000
DATABASE_URL=postgresql://USER:PASSWORD@HOST/DATABASE?sslmode=verify-full
NEXUS_ENCRYPTION_KEY=YOUR_STABLE_FERNET_KEY
```

For a new database only, generate a private encryption key:
```powershell
python -c "from cryptography.fernet import Fernet; print(Fernet.generate_key().decode())"
```

`hosted_cli.py` loads the file privately. Existing OS environment variables take precedence; use a fresh terminal if old values were exported. For Neon hosts ending in `.neon.tech`, the helper sets verified TLS with the installed certifi root bundle when no explicit CA path is specified (or when replacing the old sample Supabase CA path). For a custom CA, use its actual path and `sslmode=verify-full`. Keep password URL-encoded. Neither the CLI check nor the browser prints the database URL.

SQLite remains supported if you test hosted mode locally without DATABASE_URL, but the production server requires PostgreSQL and an HTTPS origin. The standalone local app `python app.py` retains personal/local inference through `.env` and does not use hosted login or PostgreSQL. Never expose the personal server via a public tunnel.

## Administrator dashboard and quotas

Admin can invite users, edit each regular account's quota, activate/suspend accounts (sessions revoked on suspend), configure shared providers, enable/disable the shared pool, see daily user/provider usage, monthly total attempts and reported tokens, and recent administration audit events. Users can change their own passwords; this revokes existing sessions. Public registration, email recovery, SSO, MFA and public signup are not implemented.

| Default per-account setting | Administrator | Regular user |
|---|---|---|
| Daily reserved AI attempts (including failures/retries) | No account cap | 100 |
| Shared attempts | No regular-user pool cap | 20 |
| Project creation admissions/day | No daily cap | 5 |
| Chat admissions/day | No daily cap | 50 |
| Meeting starts/day (including scheduled starts) | No daily cap | 5 |
| Concurrent job/inference ceiling per account | 4 | 2 |
| Rate limit on inference admissions | 60/minute | 30/minute |
| Current deployment account ceiling | 32 total | 32 total |

All daily counters reset at **midnight UTC**. Regular-user quota values of 0 disable that action (they do not mean unlimited). Admin role bypasses the account's daily caps; its own optional provider-specific cap can still be set to 0 if desired. Workspace safety cap: 250 project records/account. Actual provider quotas and charges apply to every account including admin. Token counts reflect only reported usage, not invented estimates or billing totals.

All quota checks are server-side. Reservations precede transmission, and failed attempts count; a crash between reservation and actual transmission may conservatively consume an attempt. Project/chat/meeting quota admissions are charged after input validation and before execution; an enqueue or write failure may still consume an admission. Policies are checked again when inference starts so queued jobs cannot bypass current account caps or suspension. Active provider requests cannot be retroactively canceled after transmission.

## Hybrid API keys

1. As administrator, open Admin → Shared providers. Enter the keys and valid model IDs you are authorized to share. Save each connection. Enable the shared pool explicitly and set its regular-user daily total (default 200; 0 disables regular shared usage). A shared provider's own optional daily regular-user provider limit of 0 means no extra provider cap.
2. In each account's **Account** page, opt in to shared inference. Shared providers are not used without opt-in and Hybrid cloud consent. Personal provider credentials can be configured in the same page.
3. Regular accounts prefer eligible shared routes, then their own keys as the shared allowance runs out or routes fail. Administrator prefers personal keys, can opt into shared keys, and is exempt from regular shared allowance caps. Both use actual provider quota.
4. Entering personal provider limit 0 removes only its extra per-provider limit, not the administrator's central regular-user quota. Setting the workspace request cap to 0 cannot bypass that central policy.

Shared keys stay encrypted in the central auth schema. Personal keys stay separately encrypted per account. Neither API returns plaintext keys. Never use multiple credentials to circumvent provider terms or usage caps. Check provider terms permit shared application use and configure billing safeguards before enabling shared keys. OpenRouter remains limited to explicitly free model IDs.

## Performance and simultaneous work

- One process-wide inference gate allows up to eight in-flight operations. An administrator may run four independent jobs/inferences; regular default two. Limits may be lowered by admin immediately for new work. Admin gets modest admission priority; waiting regular users receive turns.
- Hosted jobs start on available workers instead of accumulating a long pending queue. Conflicting work on the same project and saturated capacity return a clear busy message. Jobs can briefly appear queued during handoff. A low-level inference admission can wait up to five seconds before returning busy; resuming an interrupted engineering task retains completed drafts. Existing in-process job scheduler is not a distributed queue.
- Dependency-aware waves retain safe parallel draft generation. Known healthy/fast routes are ranked by recent measured response time; failing routes go into cooldown, and alternate funding sources are considered promptly. New/fresh default timeout is 45s (old default values migrate, nondefault choices mostly remain). File-generation requests use the configured output cap to avoid needless truncation and re-requesting. Bounded retry/fallback time windows; socket timeouts are best effort, not a hard cancellation guarantee.
- PostgreSQL connections reuse a single bounded pool (1–8 connections per process), with transaction-local search paths. This reduces connection setup overhead; the pool and Neon integration still require real PostgreSQL validation.
- No real model-response streaming or distributed worker fleet was introduced. Provider latency, availability and your hosting instance determine real speed. No instant or guaranteed completion time is claimed.

## Production configuration

Use private managed PostgreSQL (Neon or Supabase). For Neon direct connection use `sslmode=verify-full&sslrootcert=/etc/ssl/certs/ca-certificates.crt` on Linux (or a valid trusted root file). Supabase may need its own CA certificate and session pooler if the host lacks IPv6. Prefer direct/session PostgreSQL connections; the code uses transactions, advisory locks, transaction-local search paths, and schemas. Do not expose the database role or these schemas to a client/Data API.

Use a dedicated, least-privilege DB role with permission to create and own application schemas. PostgreSQL schema names `nexus_auth` and `nexus_u_<account-id>` are retained. New controls, usage and audit tables are created automatically. No manual SQL needed. Existing SQLite databases are not automatically migrated to PostgreSQL.

Set these host secrets (no actual values in source):
- NEXUS_PUBLIC_ORIGIN: exact HTTPS origin, without path.
- DATABASE_URL: private PostgreSQL URL with verify-full TLS and trusted CA.
- NEXUS_ENCRYPTION_KEY: existing stable Fernet key or new private key for a new database.
- NEXUS_DATA_DIR: persistent volume path, e.g. /data.
- NEXUS_DEV_MODE=false.
- PORT: host-managed port.

Use a Docker host that supports persistent volumes, an HTTPS reverse proxy, and operator shell access. Volume must be writable by container UID 10001. Set health path /healthz. One hosted instance and one worker only, no overlapping replicas, no shared Docker socket. Use a dedicated private service and verify host pricing. On Render configure a Docker web service and persistent disk if supported by your plan.

```sh
docker compose up -d --build
docker compose exec app python -m nexus.accounts promote venkey
# Or create-admin for a new database.
```

Compose binds loopback port 8000 and assumes a separately configured TLS reverse proxy, preserving the exact Host header. In a hosting platform, set secrets directly and use the provided operator shell. Do not commit populated environment files. If provider credentials were shared in a chat or posted online, rotate them before configuration.

## Security and release acceptance

Hosted mode uses secure cookies, scrypt passwords, hashed sessions, origin/CSRF validation, RBAC, encrypted credentials, and per-account schema/filesystem isolation. This is app/schema isolation, not separate database credentials per tenant. Administration audit records are not externally signed or independently certified. Shared-host runtime execution, automated test/repair execution, server voice transcription and GitHub read integration remain blocked; export staged code and run tests in an independent trusted sandbox. Existing personal/local mode still supports the original workflow.

Before a public rollout: verify the real PostgreSQL integration, TLS and migrations, run Docker build, check actual providers and billing limits, test HTTPS login/session behavior and suspension, establish verified database+volume backups/restore, inspect security, supply chain and privacy, load-test multiple users, set host resource/storage limits, and test responsive UI on real hardware. There is no guarantee of unlimited free hosting or provider inference. The packaged service is a private-beta deployment candidate, not a verified commercial SaaS.

## Verification commands

```powershell
python -m pip install -r requirements.txt httpx
python -m unittest discover -s tests -v
node --check web/app.js
node --check web/hosted.js
node --check web/admin.js
node tests/frontend_smoke.cjs
```

The real PostgreSQL tests require TEST_DATABASE_URL pointing to a **disposable test instance**, never the production database. They create random isolated test schemas. Hosted CI runs against PostgreSQL 16 and builds the Docker image. A real frontend browser check is available with `python -m pip install playwright`, `python -m playwright install chromium` then `python tests/browser_admin_check.py`. The verification report lists measured results and outstanding checks.
