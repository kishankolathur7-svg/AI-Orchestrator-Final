# AI Orchestrator — Windows backup export fix

For the existing AI Orchestrator installation with the Reliability Update installed.

Reported errors: test_backup_contains_runs and test_export returned HTTP 400 on Windows. The existing backup routine used sqlite3.Connection as a transaction context manager but did not explicitly close the backup connections, which can keep the temporary file open on Windows. The patch closes the destination and snapshot connections deterministically and adds a regression test that keeps connection references alive to verify closure.

**Installation:** pause jobs and stop the previous server with Ctrl+C. If a server is still listening at http://127.0.0.1:8765, close it first. Do not delete the lock file or data folder. Back up the app folder privately. Extract this ZIP directly into the folder containing app.py, replace nexus/service.py and tests/test_nexus.py, and keep .env, data, and all other files. No database schema changes. Run:

```powershell
python -m unittest discover -s tests -v
node tests/frontend_smoke.cjs
python app.py
```

Expected count: 85 backend tests (84 previous tests plus one backup-handle regression test). The source was tested with local fixtures, not Windows itself; rerun on the user's laptop. The SQLite single-instance safety lock remains enabled. If backup export still returns 400, inspect the response's error text; do not share backup contents or credentials. Do not open a second server on the same data directory.
