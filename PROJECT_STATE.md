# VillaComputer — verified project state

**Main commit audited:** `9387388997bf751a001108b27af2004cd813c7de`
**Audit run:** 2026-12-14, local Linux (Debian trixie, root, no production access)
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
| Backend unit/syntax suite | `bash villacomputer/backend/work/tests/run_all.sh` | `ALL GREEN` — syntax ok, 12 + 26 + 44 assertions, 0 failed |
| Python worker unit tests | `python3 -B -m unittest discover -s worker` | 9 tests, `OK` |
| Backend source parity | `diff -qr --exclude=data --exclude=tests villacomputer/backend/{site,work}` | identical |
| Web dependency install (CI path) | `pnpm install --frozen-lockfile` | ok |
| Web type check | `pnpm exec tsc --noEmit` | ok |
| Web production build | `pnpm build` | ok, 7 static routes |
| Mobile web smoke, 5 viewports | `node tests/mobile-smoke.cjs` against `pnpm start` | PASS 320×640, 375×812, 430×932, 844×390, 1440×900 |
| Android unit tests | `./gradlew testDebugUnitTest` | 11 tests (5 + 6), 0 failures, 0 errors |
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
