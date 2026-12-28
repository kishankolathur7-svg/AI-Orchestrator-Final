# Nexus AI — direct cloud connection tests

Installation (Windows):
1. Stop the running Nexus server with Ctrl+C and close any old browser tab.
2. Back up your original Nexus project folder, including private data, to a secure location.
3. Extract the patch ZIP into your existing NEXUS-AI folder (the one containing app.py).
4. Allow replacing the following existing source files: nexus/service.py, nexus/models.py, nexus/providers.py, web/app.js, tests/test_nexus.py, tests/test_hybrid.py.
5. Keep the existing .env and data folder; this archive contains neither.
6. Run python app.py, then open the workspace in your browser and press Ctrl+F5.
7. Under AI Infrastructure, select Test this provider. The button immediately shows Testing… and stays on that page. Repeat with another provider while the first is in progress.

Changes:
- Explicit named cloud provider probes use an independent HTTP request instead of the engineering background queue.
- Existing maximum of four gateway calls is retained; if all slots are occupied a direct probe immediately reports busy, without adding a queued job.
- Duplicate tests of the same provider are rejected while a test is active.
- A 20-second network socket timeout and 512-token output cap for direct probes shorten failures and waste. Socket timeout is not a strict end-to-end deadline.
- Consent, daily quotas, cooldowns and provider selection still apply; no automatic fallback for specific provider tests. Every actual attempted request remains measured in usage.
- General model testing, chat, engineering work and local inference retain their queue behavior. Cloud response latency is provider-dependent. No guarantee of instant AI output.

Verification: 67 backend tests passed, 18 mock-DOM frontend checks passed; concurrency test uses two deterministic mock providers overlapping while an engineering job is blocked, and timeout/cap check uses a mocked network. Live provider, Windows and browser tests not performed.

API keys should never be included in logs, chat messages or the patch. If previously shared, revoke and replace them privately before testing.
