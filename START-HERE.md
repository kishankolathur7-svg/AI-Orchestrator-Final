# Start here — AI Orchestrator

If you already created a Neon-backed login called venkey, stop the old server, back up the folder and data, and replace only source files. Keep the original `.env.production`, `.env`, encryption key and persistent data directory.

From VS Code:
```powershell
python -m pip install -r requirements.txt
python hosted_cli.py check
python hosted_cli.py promote venkey
python hosted_cli.py serve
```
Open http://127.0.0.1:8000 and sign in. Open Admin to manage user quotas; use Account to configure your own API keys. To create a new administrator instead of promoting an existing account, run `python hosted_cli.py create-admin venkey`. For local testing use NEXUS_DEV_MODE=true, NEXUS_PUBLIC_ORIGIN=http://127.0.0.1:8000 and your existing database URL in `.env.production`.

The old personal mode remains available using `python app.py`. It does not include hosted login or administrative enforcement. See DEPLOYMENT.md for database details and public-host prerequisites.
