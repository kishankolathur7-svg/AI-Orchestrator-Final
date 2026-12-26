# AI Orchestrator (Nexus AI) — Autonomous Engineering Platform

**Consolidated source release:** includes all four saved updates through the Windows backup fix. Start with [QUICKSTART.md](QUICKSTART.md), or use [GITHUB-SETUP.md](GITHUB-SETUP.md) to push the full project into a clean clone. The historical update instructions are retained for reference, but need not be installed separately.

A local-first personal and project engineering workspace for Venkey. This is an upgraded **working source application**, not a trained language model, a commercial cloud service, or a guarantee of error-free autonomous engineering. Fourteen logical agents share local or explicitly enabled cloud inference. The advanced Engineering Studio coordinates work rather than merely chatting.

## Final product documentation
- [Unified final specification, architecture and acceptance gates](docs/FINAL-PRODUCT.md)
- [Commercial capability scorecard and recommended model stack](docs/SCORECARD.md)
- [Operational runbook](docs/OPERATIONS.md)
- [Actual test evidence and remaining checks](TESTING.md)

The engineering engine supports up to 48 dependency-linked file steps, a 240-file/6 MB source snapshot, bounded parallel hybrid draft waves, structural retrieval and a source catalog. Governance includes read-only GitHub evidence, hash-linked local audit, three synthetic model probes, explicit exact-artifact release approval and reviewed project lessons. Release export includes a file manifest, review evidence and unified diff. It cannot claim independently verified production or commercial parity. Do not expose the local server.

## Quick start — Windows 11

1. Extract the archive to a directory you own, such as Documents/NEXUS-AI.
2. Open the extracted NEXUS-AI folder in VS Code.
3. In PowerShell:

```powershell
python --version
python app.py
```

Python **3.10+** is required; 3.12 was used for the packaged tests. The workspace opens at http://127.0.0.1:8765. No required pip dependencies, Node or paid subscription for the base application. If your browser doesn't open, enter the address manually. Double-click Start-Nexus.cmd as an alternative. The optional Start-Desktop.ps1 opens an Edge app-mode window when available; this is not an Electron installer.

If the old release is already running, stop it first. To preserve existing data, back up the entire old `data` folder while Nexus is closed, then copy it into the new application directory (or run `python app.py --data "D:\\NexusData"` pointing to your existing data). Database startup creates new tables and adds meeting/settings columns; prior chats, projects and tasks remain. Keep a separate copy of the old data before upgrading.

## Connect local intelligence

Open **Settings → Model connection**, save, then Test model. Check Activity log.

### Existing OpenVINO Qwen model — preferred starting point

If you already have a working OpenVINO GenAI Python environment, launch `app.py` using that interpreter. Otherwise, optionally install the compatible package:

```powershell
python -m venv .venv
Set-ExecutionPolicy -Scope Process -ExecutionPolicy RemoteSigned
.\.venv\Scripts\Activate.ps1
python -m pip install openvino-genai
python app.py
```

Choose OpenVINO GenAI, enter the actual exported IR model **directory**, and try CPU first. Then try GPU with your Intel Arc driver. NPU is model-dependent. The model itself is not included. OpenVINO GenAI and Python version compatibility, drivers and model chat formatting must be validated on your machine. Use a 4-bit 3–4B model and one request at a time on 16 GB RAM. Increase output token limit to 1536–2048 for engineering plans and small source files, subject to your model capacity.

### Ollama (alternative, with optional separate coding/review models)

Run `ollama list` if installed. Enter the exact installed model name, e.g. `qwen3:4b` if available. Nexus does not automatically download models. It connects only to the local loopback Ollama HTTP endpoint; environment proxies and HTTP redirects are blocked. Choose actual **local** installed models, not cloud tags or a local proxy that forwards data. Optional coding and QA model names can be set independently. Local inference calls are serialized; when alternate models are configured, Ollama requests unload after each generation to reduce multi-model memory pressure. This can slow switching. Cloud inference is optional; see Hybrid inference below. Local-only modes never route to the cloud.

## Hybrid inference

Follow QUICKSTART.md first. The base app still has no mandatory pip dependencies.
Copy .env.example to .env beside app.py and insert keys locally. Set each provider's exact model ID from its console and opt in with PROVIDER_ALLOW=true only after confirming pricing and eligibility. The .env parser is non-executing; OS environment values override file values. Keys are never returned to the UI or stored by the app in SQLite. Keep the file private and exclude it from version control.

Supported providers: NVIDIA NIM, Groq, Gemini API (Google AI Studio), OpenRouter (only :free model IDs or openrouter/free), Cerebras, and an optional explicitly configured remote OpenAI-compatible GPU endpoint. Providers are disabled by default. A key alone does not authorize external requests. All providers except the free OpenRouter router need an exact account-supported model ID. These are examples of where to find model IDs, not promises of free quota:

- NVIDIA: https://build.nvidia.com/
- Groq: https://console.groq.com/docs/models
- Gemini: https://ai.google.dev/gemini-api/docs/models
- OpenRouter: https://openrouter.ai/collections/free-models
- Cerebras: https://inference-docs.cerebras.ai/

Set Settings → Hybrid and explicitly permit cloud data sharing. A global UTC daily attempt cap and per-provider caps survive restart. Failed attempts and interrupted requests count. The router handles authentication failures, payment-required errors, rate limits, timeouts and malformed/truncated responses; eligible providers are tried in configured order. Rate limits trigger a cooldown. It never fabricates an answer or retries a provider within the same route. No price guarantee: budgets limit calls, not actual charges, token billing or GPU compute usage. Keep account-level billing disabled or restricted. Use separate role-specific model IDs with PROVIDER_CODING_MODEL / PROVIDER_REVIEW_MODEL and optionally reorder available providers using NEXUS_CODING_ORDER / NEXUS_REVIEW_ORDER. These are operator-selected capabilities, not independently benchmarked model rankings.

Cloud providers receive prompts and selected project context when you permit cloud sharing. Configured keys and obvious private-key blocks are redacted from cloud prompts and responses, but this is not a complete data-loss prevention system. Do not submit confidential source or proprietary datasets without authorization. The app's local storage and exported backups are not encrypted by Nexus. Use Windows device encryption and secure permissions as appropriate. Disabling cloud consent blocks subsequent remote sends even in earlier saved runs. A request already transmitted cannot be recalled.

The AI infrastructure page distinguishes disabled/configured providers, past success, cooldowns, daily attempts, latency and provider-reported token counts. It is not live quota or billing telemetry. A connection test consumes a real request attempt; it does not use a fallback when testing one provider. To update an existing run's frozen route at a safe checkpoint use Refresh model route and type ROUTE.

### Bounded verify and repair
For an approved Python/Node draft, choose Verify & repair, select one or two cycles, and type VERIFY. Each cycle uses the same local Docker isolation as manual tests. If tests actually fail, the QA model is asked for a single existing implementation file to repair; invalid diagnoses stop the loop. Test files are excluded from automatic edits. There are at most two repairs and three test runs for a single verification request. Original project files remain untouched. Re-run evidence is fingerprinted to the exact staged overlay. Inspect the new review and all staged files before applying. Heuristic source safety signals highlight potentially risky source patterns with file/line references, but do not establish security.

### Optional remote GPU
cloud_gpu/Nexus-GPU-Evaluation.ipynb is an interactive evaluation notebook, not an always-on API server. cloud_gpu/REMOTE-INFERENCE.md documents the separate endpoint connector. The remote service is optional. Without an authorized running endpoint, Nexus uses the other eligible providers.

### Deployment boundary
This implementation is a local single-user engineering application, not a certified public multi-tenant SaaS. Browser UI, Windows device, real hosted APIs, actual generated-code quality, sandbox behavior with your installed Docker, load and security testing are acceptance requirements. Never forward port 8765 publicly. For enterprise/public deployments additional authentication, HTTPS, worker isolation, independent penetration/load testing, monitored infrastructure and stronger sandbox policy are necessary.

## Your advanced engineering team

| Role | Actual workflow responsibility |
|---|---|
| Project Manager | Drafts concise requirements and acceptance criteria |
| Product Designer | Creates UI/interaction specification for appropriate goals |
| Software Architect | Produces a validated dependency-aware JSON plan |
| Frontend, Backend, AI and other engineers | Generate complete staged files using context and predecessor files |
| QA Engineer | Independently reviews staged output and parser evidence; can author a test file |
| You | Approve the plan, sandbox tests, file application and Git checkpoints |

Engineering runs are persisted in SQLite. The worker uses dependency-aware ready waves, with hybrid cloud concurrency explicitly set to 1–4 and local inference serialized. It saves each draft and records status. If a Python/JSON/JS syntax check fails it attempts one automatic repair in that build attempt. Attempts are bounded at five per file. Restart, pause, manual correction and repair are supported. No agents run arbitrary host commands directly or send messages. Model-generated plans are validated, not trusted.

### Start your first engineering run

1. Under Projects create a project and add a clear brief.
2. Optionally import an existing project folder. Only supported UTF-8 text/source files are copied to internal storage after explicit IMPORT confirmation; binary files, dependencies, secret paths and oversized files are excluded. Imports cannot overwrite. Limit one import batch to 100 files and 4 MB total, 200 KB per file; engineering snapshots are bounded at 240 files and 6 MB.
3. Open **Engineering Studio → New run** (or Start engineering run in a project).
4. Choose a stack and write a goal. Example:
   - Stack: Python
   - Goal: “Create a Python module with a function that calculates mean, median and standard deviation from a nonempty list of numbers. Raise clear exceptions on invalid input. Add unittest cases including empty input and one known dataset. Include a concise README with run instructions.”
5. The team drafts a plan of 1–48 file steps. Review requirements and dependency order. If the model emits invalid JSON, edit the plan manually or retry. Use a smaller goal if needed.
6. Type START to approve. The engineering team generates a staged overlay of the original project. Progress is visible; each direct dependency and matching project excerpts can be referenced.
7. Review every staged file and exact diff. Use Repair or Edit staged file if needed. Resume the team after repairs to rebuild affected dependents and refresh QA.
8. Run isolated tests (optional Docker setup below). Review reported exit code, test count, logs and snapshot fingerprint. A pass does not prove correctness/security; generated tests require your review. No-test or unavailable cases do not count as passing.
9. Type APPLY to write the complete staged file set inside the internal project workspace. Untested or failed-test code requires a separate explicit acknowledgement. Static failures block apply. A changed original project snapshot blocks apply.
10. Inspect the approved project, confirm RELEASE in the release evidence view when all gates pass, export the evidence-bound release ZIP, and optionally create a Git checkpoint. The previous contents are retained by the run checkpoint. Type ROLLBACK to restore the earlier file set if it has not been changed subsequently.

**No silent edits**: a model can draft files but cannot apply them, run generated code, deploy or send messages. Only the user can start the approved operations. All staged content, events and review evidence survive restart.

### Project test execution (optional)

For actual Python and Node test runs, install a compatible local Docker engine (such as Docker Desktop for Windows, if supported and licensed appropriately for your use). Docker is not required for planning, coding drafts, project export, source retrieval, Git or syntax checking.

Manually install one trusted test image:
```powershell
docker pull python:3.12-slim
# or, for Node.js projects
docker pull node:22-alpine
```

Verify your local Docker service and installed image. Nexus uses the local default Docker engine pipe on Windows and Unix socket on Linux. Other contexts, remote Docker hosts and rootless socket configurations may require separate adaptation; it does not fall back to remote Docker or host-code execution.

In Engineering Studio choose Run isolated tests, type TEST. Python uses `python -B -m unittest discover -s tests -v`; Node uses `node --test`. The test runner does not install dependencies and won't pull an image. It starts a new temporary container with network disabled, read-only staged source, non-root user, dropped capabilities, limited memory/CPU/processes, bounded output and a 90-second timeout. Nothing mounts the original personal workspace or credentials. It removes its own container afterwards.

The container must have all test dependencies already available. Pure standard-library Python and Node are the easiest first targets. Frontend browser/E2E, arbitrary build commands, Flask/PyTorch dependencies, package installation, remote CI/CD and deployment are **not** included in the default test runner. A container reduces risk but is not an absolute security boundary; keep Docker and images patched, inspect generated code, and do not execute untrusted sensitive workloads.

Parser checks: Python AST and compile without execution, JSON parsing, JavaScript syntax check if Node is installed. JSX/TS, HTML/CSS and other formats are not runtime-verified. QA reviews excerpts, not an exhaustive formal proof. The test report is tied to a SHA-256 fingerprint of the exact staged snapshot.

### Local Git checkpoints and exports

Install Git for Windows if desired. After applying a run, open the project → Git history → Checkpoint. Confirm COMMIT. Nexus uses Git plumbing to commit the **approved** text files into a dedicated local bare Git repository; no hooks, network pushes or checkout of generated code. Download a Git bundle to bring that history into your normal Git workflow:

```powershell
git clone .\nexus-project.bundle MyProject
```

The checkpoint captures the current approved source rather than an active GitHub repository. It does not automatically create GitHub issues or PRs, push, resolve remote merges or deploy. Use your own Git checkout for those actions. Project export produces a normal source ZIP, and run export includes the staged project plus a JSON run report whether or not the files are applied. These are not approved releases. Optionally configure a scoped GitHub read token to import issue and commit check evidence, without any remote writes.

### Search and retrieval

Project source search uses deterministic lexical ranking with source paths and line ranges against your approved scoped project files. The planner and engineers can retrieve relevant snapshot excerpts and direct dependencies. Existing personal notes and chat memory remain separate by project. This is lightweight retrieval-augmented generation, not an embedding index; it has bounded context and may miss related code. Model context capacity is limited, so plan small, focused changes.

## Personal AI team, learning and voice

All 14 existing roles remain. Start Professor sessions, log topics in Study room with confidence and next review date, manage task board, and use Knowledge notes selectively. No assessment submissions or external account actions. The Professor guides, explains, and asks practice questions; its responses still need independent verification.

Meetings can be started manually or planned for a local date/time. If you explicitly tick automatic start, Nexus checks for due meetings about every 20 seconds while running and queues one at a time. An overdue opted-in meeting may start when Nexus next opens. No meeting runs when the device/app is offline; this is not a hosted 24/7 service. Planned meetings without consent remain manual.

### Offline dictation (optional)

Install `faster-whisper` in the same Python environment. Obtain a compatible CTranslate2-converted Whisper model directory (e.g. a tiny/base model; English-only models only support English well). The directory must contain model.bin, config.json, tokenizer.json, and preprocessor_config.json. This download is a manual setup choice; Nexus does not fetch a model. Verify the model license and source.

```powershell
python -m pip install faster-whisper
```

In Settings enter its actual path and choose dictation language. In Conversations click Dictate, grant microphone permission, then Stop (maximum 30 seconds). Audio is temporarily decoded, processed locally on CPU INT8, and removed from the temp folder. Model files must already exist. The resulting transcript is inserted into the composer; **it is not automatically sent**. The mic stops on conversation change. Speech input is optional, dependent on browser and package availability. Local speech output uses an available local browser English TTS voice. There is no always-listening wake word.

## Data and security boundaries

This is a single-user loopback app. It uses local Host and Origin checks, per-process write token, prepared SQLite statements, path/secret-name restrictions, symlink/junction checks and CSP. It is **not a hardened multi-user server**. Do not bind to a network, expose via port forwarding, or place private project data in a shared directory. A process with access to your OS account can still access local files/services. The inference engine itself is trusted local software. No external messages, payments, academic submissions, remote commits or deployment actions.

Backups contain private content; keep them encrypted elsewhere if needed. Settings → Export workspace backup includes SQLite, source files, run records/checkpoints, local Git and prior single-file versions. Close the app before restoring into a new data directory. Keep separate backups of your model files, model licenses and environment. No 15-year software or hardware guarantee; portability and maintenance are the goal.

## Files

```
NEXUS-AI/
  app.py
  nexus/        API service, roles, storage, model gateway, run engine,
                isolated runner, Git checkpoints, retrieval and speech
  web/          warm-minimal interface
  tests/        API and static frontend tests
  examples/     focused first-run prompts and acceptance criteria
  data/         created on your device; never bundled in release
```

## Verification and remaining limits

Run:
```powershell
python -m unittest discover -s tests -v
node tests/frontend_smoke.cjs
```
Node is only required for the optional frontend smoke and JS parser. The integration tests use deterministic model fixtures exclusively in tests. They verify the real workflow, approval gates, file writes, recovery, static checks, Git and exports. Production code uses actual configured inference; it never returns simulated AI answers. Read TESTING.md for the exact verification limits.

The 16 GB laptop can develop the application with shared local inference. Actual Qwen accuracy/latency, Docker and Whisper resource use, Windows integration and visual quality need on-device testing. The system does not claim 10/10 general intelligence or unlimited autonomous operation. Parallel model inference, expanded PDF retrieval, browser-driven QA, remote deployments, advanced voice wake and full production hardening remain future work.

### Relevant documentation
- OpenVINO GenAI inference: https://docs.openvino.ai/2026/openvino-workflow-generative/inference-with-genai.html
- Ollama API streaming: https://docs.ollama.com/capabilities/streaming
- faster-whisper source and model configuration: https://github.com/SYSTRAN/faster-whisper
- Docker container run: https://docs.docker.com/reference/cli/docker/container/run/
- Git documentation: https://git-scm.com/docs/git-bundle

Software and third-party model licenses, costs, compatibility and availability may change; electricity, storage, model downloads, internet and replacement hardware are separate costs. No mandatory AI subscription.
