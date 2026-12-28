# AI Orchestrator — dedicated remote GPU integration

This patch builds on the Workspace Performance and Hosted OpenVINO updates.
It adds a server-operator-owned OpenAI-compatible HTTPS inference route while
preserving hosted authentication, Neon, account quotas, shared/BYOK cloud
providers and local OpenVINO. It does not rent a GPU or create a live endpoint.

## 1. Obtain the endpoint details

Use an authorized dedicated GPU model server (for example an OpenAI-compatible
inference service hosted on hardware you control). You need:

- Full HTTPS chat-completions URL, typically
  `https://YOUR_GPU_SERVER/v1/chat/completions`.
- Access token accepted as an HTTP Authorization Bearer token (not a password in
  the URL). The endpoint must require authentication, verify TLS, and implement
  the OpenAI-style JSON chat-completions contract.
- Exact served model ID.
- Its limits, capacity and pricing; only enable after you understand them.

A temporary notebook GPU is not an always-on model API. Do not expose free
Colab runtimes as permanent web-service endpoints or use tunnels to bypass
resource restrictions. Continue using Colab for interactive benchmarks or model
experiments. A dedicated inference service may cost money even when no
requests arrive. No unlimited or lifetime-free GPU is promised.

## 2. Install the patch

Stop your server with Ctrl+C and securely back up the existing source and
runtime data. Extract this archive over the current AI-Orchestrator project
folder, replacing only included files. There is no schema migration. Existing
.env.production, hosted_cli.py, encryption key, database and OpenVINO model files
are not replaced. No additional client dependencies are required.

Append these settings to your existing .env.production. **Replace the URL,
token and model placeholders with the actual values. Keep ENABLED=false while
you do not have an endpoint.** The model server's access token is a secret;
never upload it to Git or paste it into chat.

```dotenv
NEXUS_REMOTE_GPU_ENABLED=false
NEXUS_REMOTE_GPU_URL=https://YOUR_GPU_SERVER/v1/chat/completions
NEXUS_REMOTE_GPU_API_KEY=
NEXUS_REMOTE_GPU_MODEL=
NEXUS_REMOTE_GPU_ALLOW_USERS=false
NEXUS_REMOTE_GPU_DAILY_LIMIT=100
NEXUS_REMOTE_GPU_MAX_CONCURRENT=2
NEXUS_REMOTE_GPU_MAX_OUTPUT_TOKENS=8192
NEXUS_REMOTE_GPU_MAX_INPUT_CHARS=64000
```

When the valid HTTPS details are ready, set NEXUS_REMOTE_GPU_ENABLED=true.
The URL is exact and operator-only, not arbitrary input from the browser.
It must end in /chat/completions, with no query, embedded credentials or
fragment. The token must have 12–2048 printable non-space characters. Set the
model ID provided by your GPU server; do not invent a model identifier.
Existing local OpenVINO environment settings remain unchanged on your laptop.

The GPU-wide 100 attempts/day limit (UTC) is a configurable safety cap
(1–100000); **it applies to administrator and user traffic** and counts
attempts, not money or total tokens. Set the concurrency limit (1–4) according
to actual GPU server capacity. The input character limit is a guard, not a
guaranteed token count. Provider/server resource limits still apply.

## 3. Start and verify

Use your existing launcher; it now also loads the remote GPU variables:

```powershell
python -m unittest discover -s tests -v
python hosted_openvino_cli.py check
python hosted_openvino_cli.py serve
```

Open http://127.0.0.1:8000/login (or your configured origin), sign in, press
Ctrl+F5, and in Settings select Hybrid. Enable cloud consent. Select priorities
such as `remote,groq,nvidia,gemini,openrouter,openvino` to prefer the GPU, or
`groq,remote,nvidia,gemini,openrouter,openvino` to prefer Groq before the GPU.
Actual routing within the ordinary cloud groups is health-ranked. Local
OpenVINO runs first only when explicitly first in the entire priority list;
otherwise it can be used after eligible cloud routes fail.

Save preferences. In AI Infrastructure, select Cloud GPU (server) and click
Test this provider. A named test will not fall back to another model; a success
is evidence that the selected endpoint responded. The adapter sends a small
synthetic prompt, with a bounded output limit and the existing short connection
test timeout (up to 20 seconds); cold-start servers may take longer and need
warming via the GPU provider's own console.

The GPU card displays configuration, measured response/attempt evidence,
cooldown and quota status. Administrators see the global GPU attempt counter.
A card showing configured is not proof of actual GPU utilization. Confirm
device activity using telemetry on the GPU server.

## 4. Optional shared usage

Admins can use the configured remote route without enabling the shared
regular-user pool. Regular-user access is disabled by default. To enable it:

1. Set NEXUS_REMOTE_GPU_ALLOW_USERS=true and restart.
2. In Admin > Shared provider pool, enable shared inference and configure the
   regular-user shared allowance and account quotas.
3. Each user must opt into shared inference in their account and enable Hybrid
   and cloud consent in their workspace.

Reservations are transactional. Regular users' AI attempt and shared quotas,
the overall shared allowance and the GPU-wide cap are checked server-side;
administrator AI account quotas remain unlimited but cannot bypass the GPU
operator cap. Device admission is nonblocking; busy or oversized requests are
not charged as remote attempts. Failed transmitted attempts count. Ordinary
user credentials, model files and operator tokens remain separate. Cloud data
sharing is still required for the remote GPU because prompts leave the server.

## 5. Production deployment

Supply the same NEXUS_REMOTE_GPU_* variables in your hosting service's private
environment. Hosted inference uses the existing HTTPS transport, with
certificate verification, no environment proxy and blocked redirects.
The remote endpoint and token are never returned through tenant APIs. The
token is operator-managed (in your private environment), not a user's BYOK
credential. Store it safely, rotate it if exposed, and do not put it in Git.

If the web app deploys to a host that does not have your Windows OpenVINO
model, omit NEXUS_OPENVINO_MODEL_DIR and its associated local device settings
on that host. The GPU inference service must remain reachable independently.
The current runtime uses one hosted process; remote admission limits are
process-local and the global daily ledger uses database transaction locking.
A production multi-replica deployment requires distributed device admission.

Runtime health is learned from actual requests (timeouts, rate limits,
auth/network failures, cooldowns and successes); there is also a direct
synthetic connection test. No background health prompts are sent without
consent or budget. Transient failures allow other eligible cloud routes and
local fallback. Explicit content filtering, revoked consent, suspended access
or exhausted account quotas do not trigger bypasses. A remote-only provider
test never silently uses another provider.

This update includes mock-transport and browser-view regression tests.
No GPU service has been purchased, provisioned or contacted. Live TLS
connectivity, endpoint/model compatibility, speed, pricing and concurrent
generation capacity must be validated with your actual authorized GPU service.
The two PostgreSQL integration tests require a disposable test database;
do not point TEST_DATABASE_URL at production.
