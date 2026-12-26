# Nexus AI — Windows first launch

1. Extract the archive to a folder such as D:\Nexus. Keep the previous package and existing data folder backed up.
2. Open the extracted NEXUS-AI folder. Double-click Start-Nexus.cmd (Python 3.10+). The browser opens at http://127.0.0.1:8765.
3. Double-click Setup-API-Keys.cmd to create and open .env in Notepad, or copy .env.example to a file named exactly .env (not .env.txt), next to app.py. Enable file-name extensions in File Explorer if needed.
4. Enter your own API keys there. For each provider you intend to use, copy its current model ID from its provider's model playground/catalog and verify it is available on your free/trial plan. Set its ALLOW=true. You do not need all providers. OpenRouter can use the explicitly free router:
   ```dotenv
   OPENROUTER_API_KEY=your-private-key
   OPENROUTER_MODEL=openrouter/free
   OPENROUTER_ALLOW=true
   OPENROUTER_DAILY_LIMIT=15
   ```
   Other provider keys have separate variables in the template. Never share .env, screenshots of it or actual keys in chat. Do not enable billable providers. Free access is not guaranteed by Nexus. Do not add a payment method merely to make the tests pass.
5. Settings → Model connection → Hybrid. Check cloud consent only if you agree to send prompts and selected project excerpts to the opted-in providers. The budget defaults to 60 attempts/day; reduce it initially. Save.
6. AI infrastructure → Test this provider. The evidence table shows success/failure. Test each enabled provider individually.
7. For offline operation choose OpenVINO and your actual local model directory or Ollama and a locally installed model. In Hybrid the OpenVINO directory and optional Ollama fallback can be configured as well.
8. Create a project, then an Engineering Studio run. Start with a focused small task, review plan, approve build, inspect the staged files, run verification if Docker is available, then approve apply. Export the resulting project or save a Git checkpoint.

**Important:** The GUI works without API keys. It does not invent responses when no configured model is working. All cloud and local model connections need verification on your own machine. Existing Nexus data can be migrated at startup; back up the database and data folder while stopped before migrating. The application listens to loopback only; do not expose it to the internet.
