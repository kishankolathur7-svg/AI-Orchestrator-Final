# Nexus AI — verification evidence
Execution environment: Linux, Python 3.12.16, Node v24.24.0, Git 2.56.1. Tests run using isolated temporary project data and actual loopback HTTP API.

| Check | Result | Interpretation |
|---|---|---|
| python -m unittest discover -s tests -v | 64 passed, 26.893 seconds, zero failures | Actual source/HTTP/state/fixture checks, not real provider responses or a commercial benchmark |
| node --check web/app.js | Passed | JavaScript syntax only |
| node tests/frontend_smoke.cjs | 18 passed | Mock DOM view generation/escaping, not visual, accessibility or live browser verification |
| Python compileall | Passed | Syntax, no generated-code execution |
| Git checkpoint and clone bundle test | Passed in suite | Real local Git command and fixture roundtrip |
| Real Chromium | Blocked | Playwright present and /usr/bin/chromium launcher present; /usr/lib/chromium/chromium missing, process exit 127, so no visual or click verification |
| Docker test runner | Not live verified | No Docker CLI in this environment; test policies and results simulated; missing Docker must not earn pass |
| Hosted API provider & OpenVINO / Windows | Not verified | No user's keys, compatible local model, GPU endpoint or Windows machine used; no cost incurred |
| CI workflow | Not executed remotely | Source-check template supplied |
| Commercial parity / production deployment | Unverified | Independent engineering benchmark, security, operational, Windows, browser and other gates in docs/FINAL-PRODUCT.md |

Existing 57 Python checks retained; seven new checks cover a 12-step forward graph and rejected cycle, overlapping independent tasks and dependent context, exact release approval + artifact verification + stale source rejection + project-scoped lessons, risk ordering and tampered audit blocking, scoped read-only GitHub evidence behavior, synthetic evaluations/source map/health, and duplicate database-instance rejection. All model responses in automated suite are deterministic fixtures; the known fixture application is separately tested with unittest. No arbitrary generated code is run on host. Credentials have not been requested, read, transmitted or packaged.

To reproduce from source root:
```sh
python -m unittest discover -s tests -v
node --check web/app.js
node tests/frontend_smoke.cjs
```
Optional real UI test: install Playwright and authorized Chromium browser, then set PYTHONPATH=. (Windows PowerShell: $env:PYTHONPATH=".") and run python tests/browser_check.py. See browser script for CHROMIUM_PATH option. Real Docker test is explicit within Engineering Studio after preparing trusted images. Run model connection and probes with your own private configuration, after confirming costs. Never treat synthetic fixtures as actual model benchmark results.

This product is not a public production service; open acceptance gates are for the same final product target.

## Consolidated release validation — 26 December 2026

All four update archives were applied to the full source in chronological
order. Python 3.12.16 and Node.js 24.24.0 on Linux were used for this check.

- 85 backend tests passed, including the backup connection-closure regression.
- 36 frontend mock-DOM view/interaction checks passed.
- JavaScript syntax and Python compilation passed.
- Actual Windows behavior, live inference, provider quotas, hardware speed,
  and full visual browser validation were not independently tested here.

The current logs are in docs/evidence/.
