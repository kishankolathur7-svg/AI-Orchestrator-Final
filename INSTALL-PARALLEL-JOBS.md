# AI Orchestrator — concurrent jobs update

Includes the previous branding, responsive direct provider tests and light theme changes. Only updated source files, test files and instructions are provided. No .env or data is included.

## Installation
1. Stop the local server with Ctrl+C. Running/queued work will be marked interrupted when the application restarts; inspect saved state and manually replan/resume when appropriate.
2. Make a private backup of your entire existing app folder.
3. Extract the archive directly into the directory containing app.py. Replace matching files and add the new nexus/job_scheduler.py.
4. Keep the original .env and data folder unchanged. Run python app.py and Ctrl+F5 in the browser.
5. Settings > Model Connection: Hybrid + cloud consent; select Parallel cloud jobs and draft tasks = 2 (recommended for free APIs) or 4 (maximum). Save. Existing settings of 1 deliberately remain serial until you choose a higher value.
6. Inspect Activity and the header: running and waiting jobs appear separately. Select independent agents/conversations or projects to verify overlapping work. Stop if provider rate limits are reached; concurrent calls still count toward request budgets. Use Refresh model route for older engineering runs if their frozen model profile differs.

### Scheduling behavior
- Four bounded worker threads, limited by live parallel setting 1–4 when Hybrid/cloud consent are enabled. Explicitly local or unspecified jobs are exclusive. Independent cloud conversations and project drafting jobs can overlap. Duplicate scope jobs run in FIFO order; scope-aware dispatch can skip an earlier blocked job to start another independent eligible job. Unscoped/exclusive jobs form a fairness barrier.
- Multiple agent conversations track pending state independently. Same conversation is ordered to protect message history. Same project's queued drafting, planning, rebuild or verify tasks share scope.
- Within a meeting, independent role contributions can overlap; the coordinator summarizes only after all participants have succeeded. Local inference still protected by its own lock. The gateway remains capped at four simultaneous inference calls across jobs, draft waves and direct probes; queued or running jobs may still wait on capacity/dependencies or local fallback. No instant response guarantee.
- Existing approval, snapshot, sandbox, quota and consent boundaries remain. No database migrations are needed.
- Clear planning phase status distinguishes queued from active requirement gathering, design and architecture.
- Meeting form checks participant count before submission. A previous 400 response cannot be diagnosed without its Network response JSON; if another 400 occurs, inspect the Response tab and share the error text, not keys or private file contents.

## Verification
71 backend tests passed (29.999s) and 30 frontend view/interaction checks passed (mock DOM); JS syntax passed. Tests include controlled concurrency for distinct chats/project scopes and meeting roles, same-scope ordering, local serialization and direct connection behavior. Real provider throughput, Windows and visual browser validation are not established by fixtures. 
