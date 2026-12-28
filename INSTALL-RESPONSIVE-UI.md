# Nexus AI — responsive connection tests and interactive light UI

This patch changes the same Nexus Engineering Platform, not the database or an entirely new product.

## Install on Windows
1. Stop the running Nexus server in the VS Code terminal using Ctrl+C.
2. Back up your existing project folder, including the private .env and data. Store that backup securely.
3. Extract the patch ZIP **directly into the folder containing app.py**.
4. Allow replacing the matching files in nexus, web and tests. The archive never contains .env, model weights or a data folder; keep your existing private configuration and data.
5. In the original project terminal run python app.py. Open http://127.0.0.1:8765 and press Ctrl+F5 to reload the updated interface.
6. Open **AI infrastructure**. Press Test this provider, or Test enabled providers. Each explicit eligible cloud test starts directly and shows Testing… in the card. Test enabled providers uses groups of at most four. Every real request consumes quota.
7. Use the **Theme** button to select Aurora, Mint studio or Sunlit paper. Use **Find anything** or Ctrl+K to search pages, project names and engineering run titles.
8. Run python -m unittest discover -s tests -v and node tests/frontend_smoke.cjs if Node is installed.

## Changes and boundaries
- Redesigned original light dashboard with real signals, clickable actions and navigation.
- Three locally persistent light palettes, accessible command search, responsive layouts, provider filters, inline real connection results and last recorded successful latency.
- Explicit cloud connection probes bypass engineering queue; capacity maximum four gateway calls preserved. If occupied, a specific probe reports busy instead of silently waiting. Duplicate requests are rejected.
- Network socket timeout of 20 seconds and up to 512 output tokens for direct cloud probes; timeout is not a strict end-to-end deadline. Provider capacity/rate limits can still delay or reject requests. Do not confuse direct dispatch with instant model output.
- Consent, usage cap, cooldown and no fallback on specific provider checks remain in force. Local/general tests, chat and long engineering jobs retain existing queue behavior.
- No secrets in package. Replace previously exposed API keys privately in your existing .env before testing.

## Verification
67 backend tests passed in 27.546 seconds (including direct cloud probe concurrency while the engineering queue is blocked, consent rejection, short socket timeout and busy slot rejection). 26 frontend view/interaction checks passed in mock DOM. JavaScript syntax passed. No real providers were called; tests use fixture responses. Live visual/browser validation was attempted but blocked by missing Chromium binary. Actual visual appearance and Windows/provider performance remain unverified.
