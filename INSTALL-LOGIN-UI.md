# AI Orchestrator — Light login interface

These are full replacement files for the hosted AI Orchestrator production package.
They improve the sign-in interface without changing authentication, quota controls,
provider routing, the database, or server configuration.

1. Extract this ZIP to a temporary folder.
2. In the running project's `AI-Orchestrator/web/` folder, back up `login.html` and
   `hosted.js`.
3. Copy the two files in this ZIP's `web/` folder into that existing `web/` folder;
   accept replacement of those two files only.
4. Open http://127.0.0.1:8000/login when running locally (or your hosted /login URL),
   then press Ctrl+F5 to refresh. If necessary, restart the existing hosted server.
5. Test your usual username and password. Existing accounts work as before.

No new dependencies or database migrations are required. Keep your existing .env,
encryption configuration, hosted_cli.py, and database intact. This design assumes
the existing administrator-created account system; it does not add public registration.

The separate cryptography.fernet.InvalidToken error in the supplied log concerns
stored encrypted credentials, not the login design. Restore the correct original
encryption key from a secure backup; if the original key is unavailable, the
affected encrypted credentials must be securely reset and re-entered through an
authorized recovery procedure. Do not delete your database or overwrite the key
to try to repair the interface.

Verification: HTML/auth contract, successful and failed local API login, cookie
and authenticated state checks; JavaScript syntax and simulated password toggle,
loading, duplicate-submit protection, error recovery and successful redirect.
Live browser rendering and a real Neon connection were not tested here.
