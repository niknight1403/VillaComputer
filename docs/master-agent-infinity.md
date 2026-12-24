# Infinity MasterAgent: local read-only development plan

## Scope and evidence

`worker/development_plan.py` is a standard-library Python/SQLite local coordinator. It does not expose a remote execution API, accept arbitrary commands, install software, create Git commits, contact providers or deploy anything. Its durable role registry has **20 definitions**, not twenty running LLMs. Eight roles are mapped to five real local read-only capabilities: repository inventory, fixed innovation/documentation suggestions, resource audit, strict JSON manifest checks and Tool Forge discovery. Missing, quarantined or unverified tools are findings, not claims that the toolchain was installed. The remaining roles explicitly report `NOT_IMPLEMENTED`; their tasks are `BLOCKED`, and a blocked dependency also blocks successors. A successful audit task does not mean a project is safe to deploy. `release_ready` is always false until a separate release-acceptance system exists.

## Operator setup

Use an explicitly authorized local project directory with no untrusted concurrent filesystem mutations. Choose a **private operator-owned state directory outside the checkout**: the database records the local root and relative project paths. Never put credentials or sensitive paths in plan/worker/task IDs. No network calls are necessary. Run from the repository root with POSIX Python 3.10+:

```sh
umask 077
mkdir -p "$HOME/.villacomputer/plans"
python3 -m worker.development_plan --db "$HOME/.villacomputer/plans/state.sqlite" --workspace /authorized/project roles
python3 -m worker.development_plan --db "$HOME/.villacomputer/plans/state.sqlite" --workspace /authorized/project create audit-001
python3 -m worker.development_plan --db "$HOME/.villacomputer/plans/state.sqlite" --workspace /authorized/project run audit-001 --worker local-01
python3 -m worker.development_plan --db "$HOME/.villacomputer/plans/state.sqlite" --workspace /authorized/project status audit-001
```

Each `run` performs one eligible task then returns, with actual measured evidence on success. Use `cycle audit-001 --max-steps 20 --wall-seconds 120` instead of `run` to drain ready tasks in a bounded autonomous cycle (1–20 tasks, 5–600 seconds admission budget; fixed deadline per task plus bounded process cleanup and database contention overhead). A task whose reserved deadline does not fit remains queued. Delayed retries are not busy-polled; invoke again later. Several independently invoked workers can execute eligible tasks concurrently up to the configured global limit (`--parallelism`, default 4, max 20). Use a consistent root and parallelism when reopening the same database. A local operator can define custom dependency graphs with `PlanStore.create_plan(..., tasks=[task_spec(...)...])`; role-to-action mappings are fixed. Dependencies must exist and be acyclic; priorities and attempts are bounded; same-ID creation fails rather than overwriting evidence.

`stop` without `--plan` revokes all leases and blocks further claims. With `--plan`, it pauses only that plan. `resume` enables new claims; it never resets consumed attempt budgets. A stopped/exhausted task may remain CANCELLED and block dependent tasks. In-flight child audit processes observe lease revocation via their parent, then are terminated; no external actions are running. If the coordinator crashes, its bounded read-only child may finish independently; the persisted lease expires and the next claim recovers from the stored checkpoint with a fresh token. Late results cannot commit. SQLite transactions serialize claims. File scans checkpoint progress and validate the top-level inventory identity before resuming; concurrent filesystem mutation, hostile workloads and operating-system sandboxing are not certified by this increment. Child audits have an operator-bounded wall deadline and attempt limits, not cgroup isolation or OS memory quotas. Only completed read-only audit tasks are exposed; actual builds and sandbox gates remain unimplemented here. Tool Forge probes only protected fixed local tools in their own bounded process groups. Stop attempts graceful child cleanup then forced termination; this is not a general process sandbox.

Test command: `python3 -B -m unittest worker.test_development_plan -v`. Reports contain fixed metadata, suggestions and filenames, not raw source, exception bodies or credentials. A missing or malformed manifest does not pass its gate. Manifest checks cover only package.json, app.json and package-lock.json; no dependency vulnerability or secret-leak scan is implied. Resource measurements use the existing optimization audit and its stated host/sample limits.

## Backend-bound fixed audit plan

The first remote plan increment uses the existing PHP JobStore and its durable
SQLite job leases, rather than a second independent scheduler. Admin-only
`POST /api/v1/jobs/infinity-plans` accepts exactly
`{"id":"audit-001","project":"relative/python-project","target_worker":"worker-id"}`.
Select an individually enrolled worker whose operator has explicitly authorized
the project under its `VC_WORKSPACE`, and enabled both `tool_forge_audit` and
`sandbox_run` with `VC_SANDBOX_ENABLE=1`. No shared-key workers, absolute paths,
arbitrary commands, model provider calls, GitHub changes, or installs are admitted.

The fixed two-step DAG runs real Tool Forge inventory first and isolated Python
syntax compilation second. Both jobs are atomically persisted with one attempt
each; the syntax job cannot lease until the first job reports appropriately
structured, nontruncated evidence. The target worker ID is checked in both
normal claims and direct lease events. The results are still worker reports, not
independent attestation of the identity or revision of a remote checkout.
`GET /api/v1/jobs/infinity-plans` lists the latest 50; append the ID to get
authoritative linked job IDs, dependency state, result hashes, and revision.
`POST /api/v1/jobs/infinity-plans/audit-001` with
`{"paused":true,"expected_revision":0}` pauses future leases; use the current
revision and paused=false to resume. The global intake gate still applies.
Neither pause asserts that running processes stopped. Cancel a specific job
using the existing admin cancellation route; a terminal failed or cancelled
prerequisite blocks the dependent job. No job in this plan can be manually
restarted or requeued; create a new explicitly authorized plan after diagnosing
a failure. Expired single-attempt work fails rather than being silently replayed.
A missing worker, a blocked syntax runner or lack of Python files is never
reported as successful. The two audit tasks can succeed, but `release_ready`
remains false; this is not a full development E2E or independent model swarm.

Backend integration tests use actual PHP/PDO SQLite and the source or packaged
worker; native CI additionally requires Bubblewrap to execute the real second
step. The standard backend run deliberately verifies cancellation instead of
claiming native isolation.
