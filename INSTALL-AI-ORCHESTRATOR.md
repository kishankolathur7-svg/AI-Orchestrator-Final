# AI Orchestrator — application name and responsive UI update

This patch keeps the existing platform and uses the standard spelling “AI Orchestrator” for its user-facing name. It includes the earlier responsive connection-test and light-theme UI changes; you may apply it directly over the original Nexus AI Engineering Platform or the responsive UI patch.

## Windows/VS Code installation
1. Stop the running local server with Ctrl+C.
2. Make a secure backup of your existing project, including private data and .env.
3. Extract this ZIP directly into the existing application folder containing app.py, replacing matching files.
4. Keep your original .env, data/ directory and model files. None is included or rewritten.
5. Run python app.py and refresh the browser using Ctrl+F5. You may keep using Start-Nexus.cmd; its filename remains unchanged for compatibility.

The name is updated in the window title, sidebar, footer, main logo, application status and prompts, launchers, and agent identity prompt. Existing database and package identifiers, API header, localStorage key, internal filenames, environment variables, and data remain compatible. AI model provider names/weights are not changed. All prior light themes remain available.

Direct connection tests show immediate progress, use the existing four-call capacity, and apply a 20-second network socket timeout. Actual provider results remain subject to external response latency/rate limits. Chat and long engineering work retain their existing queue behavior.

No private credentials are included. Revoke and replace previously shared API keys before use, in your private .env.
