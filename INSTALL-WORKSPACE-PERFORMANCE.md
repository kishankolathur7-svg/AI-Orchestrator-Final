# AI Orchestrator — workspace performance patch

Applies to the consolidated AI-Orchestrator-Production source package (hosted and desktop modes). Addresses the reported 37–38 second /api/state latency.

## Install

1. Stop the running AI Orchestrator server using Ctrl+C. Ensure no other instance is running.
2. Back up your existing source folder, database and persistent data securely.
3. Extract this ZIP into a temporary folder. Copy its files into the existing AI-Orchestrator project folder, preserving the paths. Accept replacement of only the included source/test files.
4. Do not replace .env, .env.production, hosted_cli.py, recover_credentials.py, login.html, hosted.js, or your hosted-data directory. They are not part of this update.
5. Run:

   ```powershell
   python -m unittest discover -s tests -v
   python hosted_cli.py serve
   ```

   Keep TEST_DATABASE_URL unset unless it points to a **disposable test database**.
6. Open http://127.0.0.1:8000/ and press Ctrl+F5. In DevTools > Network, measure the first state request and a subsequent warm state request. The response now also contains a Server-Timing header recording workspace duration on the server.
7. After verifying locally, copy the same patch files into your cloned AI-Orchestrator-Deploy Git repository for the deployment commit. Do not upload secrets or runtime data.

## Changes

- Read-only batches group independent workspace and inference-statistics queries. PostgreSQL uses psycopg pipeline mode when libpq supports it; the fallback uses one connection and serial reads. SQLite keeps normal row ordering and data shapes.
- PostgreSQL uses transaction-local configuration in one statement; schema initialization batches trusted, static DDL and default inserts. No schema migration or data deletion is introduced.
- Account dashboard statistics now use a bound SQL aggregation instead of repeated counting queries.
- Existing per-request session checks, encrypted personal/shared credentials, live quota admission transactions, and independent project isolation remain in place. No credentials or private workspace data are cached in the browser.
- Browser full-state refreshes are coalesced; post-mutation refreshes wait and then request fresh data. Active hosted jobs poll 3 seconds after the previous refresh finishes; idle hosted state polls after 12 seconds, and hidden tabs skip scheduled polls. Desktop cadence remains 1.8 seconds after completion.
- Routine state reads omit full proposal contents, and notes are truncated in SQL (240 characters), preserving existing response semantics.

## Verification and limitations

The automated suite and mocked driver/frontend checks run against isolated local fixtures. The optional PostgreSQL integration test now exercises batched state and inference reporting on a disposable test schema. Your live Neon latency is not measured here. No guaranteed speedup is claimed, because database region, network latency, cold start and resource contention still matter.
