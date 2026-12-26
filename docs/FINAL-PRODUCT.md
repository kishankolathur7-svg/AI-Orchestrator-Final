# Nexus AI — Autonomous Engineering Platform
## Product definition and final acceptance specification

**One target:** a local-first AI engineering control plane that turns authorized engineering goals or tickets into reviewable, tested, reproducible changes. Its deterministic engine, not the language model, owns permissions, state, execution and evidence. The included implementation is a substantial single-user desktop foundation for the target; it is not a certified commercial service and does not itself train a frontier model. A production claim is conditional on the gates below.

### Roles, users and boundaries
Developer/owner: import selected project sources, choose model and privacy policy, review plan, authorize bounded work, examine evidence, apply or export changes. Reviewer: approve exact evidence and release manifest (currently the same local owner; independent identity is a target requirement). Operator: manage allowlisted runner images, providers, recovery, cost and reliability. Organization admin/security: separate identity, access, policies and audit retention required in shared deployment. Fourteen logical role prompts support engineering, coordination and learning; these are not fourteen independent trained models. No unattended host shell, payment, public deployment, credential access, push or destructive action is authorized by a model. Existing notes, chat, task board, meeting, study, voice and project management remain available.

### Essential capability contract
| Capability | Included implementation | Final target acceptance |
|---|---|---|
| Work intake and planning | Project brief, manual plan, read-only GitHub issue/check import, structured file DAG, human approval | Issue/webhook ingestion with signed validation, duplicate suppression, requirements traceability, multi-repository plans |
| Repository understanding | Validated UTF-8 workspace import, source catalog, AST symbols/line citations, bounded retrieval, immutable base | Scoped repository indexing at realistic scale, incremental code graph and semantic retrieval, branch/worktree support, benchmark retrieval |
| Implementation | Staged whole-file draft, topological scheduling, parallel hybrid waves max 4, role model routing, five-attempt per step limit | Typed patch/edit/delete operations, dependency-aware merge/conflict resolution, independent evaluator, workspace worker per job and leased jobs |
| Testing/debugging | Parser checks, isolated unittest/node test, nonempty test evidence, max 2 repair cycles excluding tests, QA review | Approved pinned build/test toolchains incl. dependency installs from verified cache, integrations, E2E, SAST/SCA, mutation/security tests, independently authored tests |
| Review and release | Diff/ZIP/Git checkpoint/bundle, base/overlay SHA, exact-evidence approval, audit integrity, reviewed lessons | Protected branches, PR integration, independent reviewer roles and signatures, CI artifact attestations/SBOM, reversible deploy approvals |
| Operations | Local queue/jobs, restart interrupted state, staged checkpoint resume, health, SQLite backup, rate cooldown, quota ledger | Durable queue leases, cancellation, metrics/tracing, alerts, backup restore drill, SLOs, incident response, cost metering and tenant quotas |
| Security | Loopback, CSRF write token, path/size controls, cloud consent, config redaction, Docker command restrictions, risk heuristics, local audit hash chain | SSO/RBAC, TLS, secret broker, per-tenant isolation and egress policies, independently tested threat controls, external append-only audit |
| UI | Original light-only native-browser or Edge app-mode workspace; accessible labels and status; operations, source map, release views | Cross-browser/Windows accessibility and responsive acceptance, end-to-end workflow tests, human review ergonomics |

### Architecture / data flows
```mermaid
flowchart TD
  U[Owner: light workspace] --> API[Loopback HTTP API / session gate]
  API --> P[Project scope + requirements + approval policy]
  P --> D[Durable run state / dependency graph / job queue]
  D --> R[Lexical retrieval + source map + reviewed lessons]
  R --> M[Model router: local or explicitly opted-in cloud]
  M --> D
  D --> W[Staged immutable base + transactional drafts]
  W --> T[Parser + local isolated Docker test runner]
  T --> D
  W --> V[QA and snapshot-bound evidence gate]
  T --> V
  V --> H[Explicit human release approval]
  H --> A[Apply / rollback / diff / ZIP / Git bundle]
  API --> G[Read-only GitHub API evidence]
  G --> P
  API --> O[Health, audit chain, model probes, usage ledger]
  D --> S[(SQLite + filesystem data)]
  O --> S
```
The code path is `app.py` to `nexus/service.py`; `engineering.py` handles the state machine; `dag.py` validates graph/waves; `retrieval.py` indexes source; `models.py` and `providers.py` route model requests; `sandbox.py` executes only approved fixed suites; `governance.py` computes gates and release manifests; `integrations.py` reads external evidence; `evaluation.py` runs synthetic probes; `gitops.py` handles local Git; `store.py`, `workspace.py` persist; `instance.py` enforces single data owner. Web UI is HTML, CSS and vanilla JS, no frontend build. Source and artifacts stay on the device except explicit provider prompt excerpts and GitHub reads. Gateway redacts configured keys and private-key patterns, but is not comprehensive DLP.

For a shared service, retain the same logical contracts but replace loopback auth with HTTPS/API auth + OIDC, enforce authorization on each resource, PostgreSQL transactions and tenant keyed rows, use an outbox/lease system (e.g. worker queue backed by Postgres or Redis with durable job state) and per-run disposable VM/microVM workers, encrypted object storage for content-addressed snapshots, secret broker/KMS and remote append-only audit. Require network-deny default with narrow egress broker. Service layer must not let model output directly invoke privileged APIs. A policy decision records principal, tool, scope, artifact hash, permission and expiry; approvals verify at use time. Events must be idempotent and tied to run/step IDs; use optimistic version checks and fenced leases for work claiming. These are requirements, not implemented hosted components.

### Engineering run and maintenance workflow
1. Owner creates project, imports scoped source; optional GitHub issue/check reads record external data, treated as untrusted. Owner can choose issue as goal. No repository clone or remote writes occur.
2. Requirements and architecture prompts get bounded project excerpts, approved notes/lessons. Plan is validated as 1–48 unique file steps, dependencies checked including forward references/cycles, paths checked. Review/edit plan; START explicitly.
3. Scheduler uses immutable per-wave overlay; ready steps can overlap (hybrid, 1–4), local model serialized. Each unique file draft and step status persist; dependency failures block successors. Pause finishes started wave; retry retained failed tasks. No model-produced commands are executed on host. 
4. Parser result and QA review are separate evidence. TEST/VERIFY explicitly allows fixed isolated local suite; bounded automatic repair selects one implementation file and preserves tests. Stop on invalid diagnoses or insufficient evidence. Static checks can skip unsupported languages; a skipped parser must not be interpreted as pass.
5. Review diffs and test evidence. Release gate verifies plan completion, no parser failures, exact current base/applied snapshot, nonzero tests with exit code 0 on exact overlay, no matched high/critical source heuristics and audit chain integrity. RELEASE requires exact evidence and manifest fingerprints and review note. Changes invalidate approval; external GitHub check results never substitute for exact-snapshot local evidence. Export package with manifest, evidence, patch; no deployment. APPLY has a legacy explicit untested override for local drafts, **not** a production release bypass. Rollback is guarded by checkpoint and stale source checks. Complete release lesson optionally stored per project.
6. Maintenance is another scoped engineering goal within the same product: issue triage, inspect logs, plan remedy, test and review. Shared production must add scheduled jobs, monitoring events, signed CI callbacks, protected PR creation and deployment adapter; every external side effect gets independently enforced approvals, provenance and reversible rollout.

### Data model and trust
- SQLite: project/task/note/chat/meeting/study; runs, base snapshot, steps and dependencies, drafts, events, checkpoints; usage and model evaluations; Git checkpoints; external evidence; release approvals and reviewed memory; chained local audit. Filesystem: sanitized project tree and Git metadata. Each file in package has path, UTF-8 byte size and SHA-256. Hashes establish consistency, not identity or authenticity; local DB administrators can rewrite the entire chain.
- Freeze route at plan, current cloud consent/limits rechecked before sending. Explicit provider opt-in and daily attempts counted transactionally; cooldown/fallback. Limit counts attempts, not guaranteed charges; provider billing caps / account terms remain authoritative. Only private .env or OS variables contain API keys. No plaintext key in shipped source. Local DB and exports not app-encrypted; use OS disk encryption and user ACLs. Do not expose port or mount user directories to runners.
- Treat source, tickets, logs, model text and tool output as untrusted; prompt rules do not replace policy. Never send secrets or regulated data to providers without approved agreements and DLP. Model QA is not an independent reviewer. Validate outputs structurally; never infer runtime success from model prose.
- Current sandbox uses local Docker, no network, read-only staged source, nonroot, cap drop, no-new-privileges, CPU/memory/PID limits, timeout, clean temporary working folder; no fallback host execution or auto image pull. Local image tags are mutable; use independently verified digest-pinned toolchain and hardened remote execution for hostile repositories. Real sandbox escape and trust testing are acceptance gates.
- Local security posture is single-user trusted OS session, not multi-user auth. GETs readable by local processes, no remote access. Audit reflects accepted local actions and selected events, not every request or privileged system event. Recovery must preserve audit, snapshot and logs with retention policy.

### Technology decisions
Current Python 3.10+ standard library, SQLite, browser UI, optional Node parser, Git, Docker. Minimal dependencies suit Windows 11 and 16 GB physical RAM. OpenVINO/Ollama are local providers, remote API adapters use HTTPS and capped requests. The page file is not GPU VRAM; avoid simultaneous large local models. A hosted service can adopt FastAPI or similar typed API plus Postgres/worker queue rather than expose the bundled development HTTP server. Use OpenTelemetry, metrics exporter, incident dashboards, object store/KMS, managed identity; choose vendor after deployment region/budget confirmed. Use lexical source map for small projects; embedding/index service only after retrieval evaluation demonstrates benefit. Add IDE extension, voice, mobile call handling, UI generation, scheduled learning, and multi-modal inference only when justified; they are optional to engineering readiness.

### Operational design and acceptance gates (same final target)
| Gate | Proposed acceptance criteria; not claimed measured unless explicitly stated |
|---|---|
| Functional and regression | All included tests green; independent 100-task representative benchmark with hidden tests, real repos from varied stacks (at least 20 existing-code repair tasks, 20 multi-file feature tasks). Record pass@1, regression, test preservation, recoveries, human intervention and cost. Set minimum 80% resolved on agreed benchmark and zero unapproved side effects. Calibrate against comparator on same tasks/budget. |
| Engineering quality | Reproducible passing CI on real branch; full integration/E2E and accessibility tests; target no unreviewed high/critical findings from independent SAST/SCA and security tests. Correctness requires human review; heuristic and synthetic probes insufficient. |
| Identity and tools | Tenant isolation tests, RBAC negative tests, protected merge, revocable scoped GitHub App credentials, verified webhooks, least-privilege issue/CI adapters. All writes and deployment require approval tied to exact artifacts, with signed provenance. No cross-project access or secrets in exports/logs. |
| Secure runners | Pin verified image digests, SBOM, scanner, pre-baked deps, sandbox escape/red-team, block network and host mounts, resource limits, isolate malicious test output, ensure cleanup under timeout/restart. Do not accept user-authored pass text without independent runner evidence. |
| Operations/reliability | For hosted service: target 99.9% monthly control-plane availability (provider failures separately), p95 control API under 500 ms for agreed 20 concurrent users excluding inference; 100-job fault/retry stress, no duplicate side effects, durable job cancellation. RPO 15 min/RTO 2 h via actual restore test; external status/alerts and incident runbook. For laptop: measure resource and battery profile; one local request, one sandbox, no paging storm. |
| Cost | Per-provider token/cost and compute budget, hard spending stop at account and platform, redaction, transparent reports; zero unapproved paid requests, quota exhaustion and fallback drills. |
| Model quality | Evaluate local and enabled cloud roles with independent real tasks; report latency p50/p95, output validity, benchmark solve rate, failure categories and budget. Synthetic three-case probes only check connection/format basics. |
| UX | Windows 11 / Edge + Chrome and Linux browser execution, keyboard navigation, contrast, responsive layouts, screen-reader labels, real screenshots and end-to-end flow. Light colors only. |
| Deployment | Staging/production separation, verified PR/CI, human release approval, deployment health, canary/rollback drill, security review and sign-off. No deployment connector in current source. |

Benchmarks should preserve exact commit, task dataset rights, model IDs, prompts/settings, time, budget, independent test hashes, run logs, and artifact hashes, and distinguish unavailable from failed. This document defines the single final product and its gates; it does not assert commercial-level parity or imply a subsequent numbered product version.
