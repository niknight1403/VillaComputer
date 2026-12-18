# VillaComputer — verified project state

**Base commit:** `69e305a805cad151012b8e98dcf04dc73a0f9992` (the job-engine work below is on top of it)
**Audit run:** 2026-12-14, local Linux (Debian trixie, root, no production access)
**Last change:** generic job engine, schema v2 with a verified migration backup, and a real
`file_analysis` executor in the worker (same day, second pass)
**Product version:** `1.0` / versionCode `1` — **a 2.0.0 version bump is not justified by the current state and was not made.**
**Release gate:** `BLOCKED` (see `RELEASE_GATE.json`)

Everything below is either a command whose exit status was observed in this run, or
explicitly marked as not verified. Nothing is inferred from CI history alone.

## Verified in this run (2026-12-14)

Toolchain actually used: PHP 8.4.28 (`pdo_sqlite`, `sqlite3`), Python 3.11.18,
Node 24.22.1, pnpm 9.15.9, OpenJDK 21.0.13, Gradle 8.11.1, Android SDK
platform 35 + build-tools 35.0.0, Playwright Chromium 141.

| Check | Command | Result |
| --- | --- | --- |
| Backend integration (shared key + per-device keys) | `python3 tests/compute.py` | exit 0, both modes |
| Backend unit/syntax suite | `bash villacomputer/backend/work/tests/run_all.sh` | `ALL GREEN` — syntax ok, 12 + 58 + 73 assertions, 0 failed |
| Python worker unit tests | `python3 -B -m unittest discover -s worker` | 18 tests, `OK` |
| Backend source parity | `diff -qr --exclude=data --exclude=tests villacomputer/backend/{site,work}` | identical |
| Web dependency install (CI path) | `pnpm install --frozen-lockfile` | ok |
| Web type check | `pnpm exec tsc --noEmit` | ok |
| Web production build | `pnpm build` | ok, 7 static routes |
| Mobile web smoke, 5 viewports | `node tests/mobile-smoke.cjs` against `pnpm start` | PASS 320×640, 375×812, 430×932, 844×390, 1440×900 |
| Android unit tests | `./gradlew testDebugUnitTest` | 11 tests (5 + 6), 0 failures, 0 errors |
| Job engine store | `php tests/job_state_test.php` | 73 assertions, 0 failed |
| Job engine routes | `php tests/job_routes_test.php` | 58 assertions, 0 failed |
| Android debug APK | `./gradlew assembleDebug` | `app-debug.apk`, 18,861,552 bytes |

APK manifest facts read from the built artifact (`aapt2 dump badging`):
`package com.villacomputer.app`, `versionCode 1`, `versionName 1.0`,
`minSdk 26`, `targetSdk 35`, permissions `INTERNET` and `ACCESS_NETWORK_STATE` only.

## Defects found and fixed in this run

1. **Web production build was not reproducible outside pnpm.** A plain
   `npm install && next build` failed with `Module not found:
   '@github/mini-throttle'` from `@primer/react`. Cause: npm resolved
   `@github/mini-throttle@2.2.0`, whose published tarball contains no `dist/`
   directory although `main` points at `dist/umd/index.js`. CI never saw it
   because `pnpm-lock.yaml` pins `2.1.1`. Fixed by declaring the dependency
   explicitly at `2.1.1` in `package.json` and in the lockfile importer, so both
   package managers resolve a working build. Verified with both `pnpm` and `npm`.
2. **Fabricated job fields in the public API.** `vc_job_public()` returned
   `job_type => 'Job'` and `priority => ''` because the `jobs` table has no such
   columns. Android renders `Priorität ${job.priority}`, so the app displayed an
   empty priority. The view now reports the real queue semantics
   (`job_type => 'generic'`, `priority => 'FIFO'` — the store is ordered by
   `updated_at` and has no priority support). `tests/compute.py` asserts this.

## Observed architecture (unchanged by this run)

- Android: Kotlin, Jetpack Compose, `com.villacomputer.app`, min SDK 26, target SDK 35,
  Java 17 target, OkHttp, kotlinx.serialization, SQLite, coroutines, Android Keystore
  AES-GCM token storage, Robolectric unit tests. API base `https://villacomputer-api.tooyn.io`.
- Backend: PHP 8.2+ with PDO SQLite/WAL, two source copies `backend/work` and
  `backend/site` that are kept byte-identical; `site/data` is environment-specific.
- Compute worker: Python, one-time enrollment codes, per-device keys, key rotation and
  revocation, heartbeat, expiring leases, single-job claim per worker, idempotent
  result submission.
- Web: Next.js 15.5.29 + React 19 + TypeScript, static audit dashboard, installable
  web app manifest and generated icons.
- CI: `.github/workflows/compute.yml` (PHP + worker + Android) and
  `.github/workflows/mobile-ui.yml` (tsc + build + 5-viewport browser test).

## Not verified — remains open

- Effective production web server configuration, TLS, and whether `app.db`, WAL/SHM,
  backups and keys are actually unreachable at the deployed edge.
- Any deployment, migration or restore against the live database.
- Signed release artifact and signing provenance. Only an unsigned debug APK exists.
- Real LLM inference, any provider credential, and any Ollama instance. All remain
  `NOT_CONFIGURED`; no such capability is simulated anywhere in the tree.
- A worker running on a separate real machine over the network with TLS. All worker
  evidence is loopback.
- ~~GitHub Actions runs for the commits produced in this run~~ — now verified: the merged
  commit `38a84bd` passed `VillaComputer checks` (run 49205682039) and
  `Mobile UI verification` (run 49205682051) on `main`.

## Historical note

The 2026-12-14 archive audit of `VillaComputer-Backup.zip` that preceded the PHP/Python
diagnostics implementation is preserved in git history. Its statements that Java, PHP
and the backend test suite were unavailable described that earlier workspace, not the
current state; they have been superseded by the verified table above.

## Job engine — what now actually exists

The generic job store was a state machine with no way in: `POST /api/v1/jobs/{id}/events`
answered `503 NOT_CONFIGURED` and nothing could ever leave `QUEUED` except by expiry.
It is now a working engine with a real worker on the other end.

**Transport and dispatch.** Jobs carry a validated slug `kind` and a JSON payload (16 KiB
cap). `POST /api/v1/worker/claim` leases the oldest queued job *of a kind the calling
worker declares it can execute*, inside one `BEGIN IMMEDIATE` transaction, so two workers
polling at the same moment can never receive the same job. A worker that offers no
matching kind receives `job: null` — the engine does not pretend a job was dispatched.

**Trust domains stay separate.** Workers authenticate with their own bearer key and can
only touch the lease they hold; users authenticate with a session and can only read their
own jobs (admins: all). A session token on a worker route is `401`; a worker key on a user
route is `401`. Both directions are tested.

**Failure handling.** A worker reports `ok: false` with `error_class` `transient` or
`fatal`. Transient failures go back to `QUEUED` while attempts remain; fatal failures and
exhausted attempts end in `FAILED` with `dead_lettered_at` set. `GET /api/v1/jobs/dead-letter`
lists them (admin only) and `POST /api/v1/jobs/{id}/requeue` restores the attempt budget
while keeping the checkpoints. An unclassified failure keeps the previous behaviour and
fails the job, so nothing retries by accident.

**Checkpoints and resume.** `job_checkpoints` stores strictly increasing, lease-holder-only
snapshots (16 KiB each). A claim returns `checkpoint_seq` and `resume_from`, and the worker
uses them to continue instead of restarting: `file_analysis` sorts the top-level entries,
records how many are finished plus the running totals, and skips the finished ones on a
retry. The test proves a resumed scan walks two of three entries and still reports the
complete count.

**Idempotent results.** A result is hashed; a repeated `finished` event with the same
result and a different event id returns the stored job instead of a `409`, so a lost
response cannot turn a success into a failure. A *different* result after success is
refused.

**Real execution.** `worker/worker.py` executes `file_analysis` for real: it resolves the
target against `VC_WORKSPACE`, refuses absolute paths and `..` that leave that root,
refuses to follow symlinks out of the tree, caps depth (32) and entries (200 000), and
reports `truncated` instead of pretending it saw everything. The kind is opt-in per worker
(`--kinds` or `VC_KINDS`), so an existing diagnostics-only worker behaves exactly as
before, and a worker asked for a kind it cannot run exits with an error instead of
claiming it.

**Schema v2 with a verified backup.** `JobStore::migrate()` detects a database that predates
the new columns, copies it with `VACUUM INTO`, then verifies the copy: `PRAGMA integrity_check`
must be `ok`, `jobs` and `job_events` must exist, and both row counts must match the live
database. Only then are the columns added. Any failed check throws and the migration does
not run. The backup is kept next to the database for a rollback and recorded in
`job_migrations`. This is the backup-and-restore requirement applied to the only migration
the project has needed so far; a production host migration is still unperformed and
unproven.

## Still open after this increment

- `file_analysis` is the only generic kind with a real executor. `software_build`,
  `test_run`, `git_operation`, `llm_inference` and the rest have **no** worker, and the
  engine reports that honestly instead of faking a result.
- No DOT chat, workspace, terminal, file explorer or project memory exists.
- No LLM provider, no Ollama, no live inference. Unchanged.
- No signed release, no verified deployment, no migration against a real host database.
- The Android app ignores the new `kind` and `dead_lettered` fields; it does not yet show
  dead-letter state. The client already tolerates unknown keys.

## Follow-up: CartPulse-inspired optimization audit (2026-12-14)

Main 181715257 passed compute CI 49244300502 including Astra replay guard. See docs/cartpulse-integration-audit.md for static APK evidence and decisions. The new optimization_audit job is a read-only implementation using measured CPU/RAM/filesystem data and fixed rules; approval/apply/undo and native UI are future work. New CI pending. Experiential adapter exists but live inference remains unverified. Historical audit statements above predate this adapter. Release remains blocked.

## 2026-12-18 — two repository integrations and a verified host decision

**Free Route Hunter** (`niknight1403/Free-Route-hunter`, pinned `af5d03c`) is
integrated as a service, not as copied code: `worker/free_routes.py` validates
its `/v1/capabilities` manifest against the published schema and the job kind
`free_route_audit` stores what was actually measured. 15 contract tests plus an
end-to-end run through the real API (`tests/compute.py`) cover the happy path,
every HTTP failure class, redirects, oversized and tampered manifests, and the
honest `NOT_CONFIGURED` answer when no gateway is set. No live gateway exists, so
no provider is claimed available.

**VillaForge Werkzeug-Schmiede** (`niknight1403/villaforge-werkzeug-schmiede`,
pinned `82872f4`, MIT) is vendored byte-identically (`tools/schmiede/`, sha256 in
`vendored.json`) and executed through the job kind `tool_run`. The wrapper
confines the target to `VC_WORKSPACE`, refuses traversal and unknown tool ids,
strips worker credentials from the child environment, and reports
`RUNTIME_MISSING` when node is absent instead of pretending the tool ran. 9 unit
tests and an end-to-end API run.

**Hosting.** `docs/hosting.md` records the verified 2026 options with their
sources and the decision: Oracle Cloud Always Free `VM.Standard.A1.Flex`
(2 OCPU / 12 GB, 200 GB) is the only verified option that is free forever *and*
runs every component. Railway and Koyeb are rejected on documented evidence.
Two limits stay open and are not glossed over: account creation needs the owner's
identity, and no container image was built because this environment has no Docker
daemon.

### Verified in this pass

| Check | Command | Result |
| --- | --- | --- |
| Worker suite | `python3 -B -m unittest discover -s worker` | 99 tests, `OK` |
| Repo Python suite | `python3 -B -m unittest discover -s tests -p 'test_*.py'` | 40 tests, `OK` |
| End-to-end backend | `python3 tests/compute.py` | exit 0, both key modes, including the two new kinds |
| PHP suite | `bash villacomputer/backend/work/tests/run_all.sh` | see CI |

