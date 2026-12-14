# Compute diagnostics update

See README.md for the tested PHP/SQLite/Python diagnostics path and deployment requirements. The following archive audit predates this implementation.

# VillaComputer — verified project state

**Input:** `VillaComputer-Backup.zip`, inspected 2026-12-14. **Release:** the archive reports Android version `1.0` / versionCode `1`; no 2.0 release is supportable yet. **Gate:** BLOCKED.

## Observed architecture
- Android: Kotlin, Jetpack Compose, package `com.villacomputer.app`, min SDK 26, compile/target SDK 35, Java 17. Uses OkHttp, kotlinx.serialization, local SQLite, coroutines and Robolectric tests.
- Backend: PHP 8.2 + PDO SQLite/WAL, `backend/work` and `backend/site`. Their PHP/HTML source matches; `backend/site/data/app.db` is an environment-specific live database and is intentionally excluded from this working copy.
- API URL in Android build config: `https://villacomputer-api.tooyn.io`.
- Local state and offline mutation queue are in SQLite. The archive baseline stored bearer tokens as plain values; this revision encrypts newly saved tokens with Android Keystore AES-GCM and invalidates legacy plaintext tokens when read.
- Backup includes debug and unsigned release APKs; these are build outputs, not source-of-truth release evidence, and are excluded from the working copy.

## Verified gaps
- Backend schema initialization creates realistic demo records and a demo administrator; backend mutation routes synthesize telemetry, job progress, runner credentials, tunnel checks, checkpoint handoffs, and LLM routing results.
- Android first-run refresh and 401 recovery call `/api/v1/auth/demo`; offline seed snapshots contain hardware and job claims presented as live.
- Public registration, bearer-token storage/rotation, RBAC/resource isolation, and rate limiting are incomplete.
- No authenticated worker protocol, actual scheduler/runtime, LLM provider configuration, Ollama integration, training/evaluation runtime, durable event bus, artifact store, or live observability integration was found in the inspected project.
- Supplied Nginx file is a static-site template and does not prove the effective production PHP/hosting rules. Deployment and direct-file protection remain unverified.
- The archive tests covered Android activity/cache/URL/settings and asserted demo seed records; the demo assertion is replaced by an empty-baseline test here. No backend test suite or live deployment acceptance evidence is included.

## Verification
- Web TypeScript: `pnpm exec tsc --noEmit` passed.
- Audit JSON documents parsed successfully; source parity check passed for `backend/work` and `backend/site` (excluding the site-specific data directory).
- Responsive audit preview verified in-browser at 360×477 and 1280×800.
- Android tests were blocked: no Java executable or `JAVA_HOME` in this workspace. PHP syntax/live checks were blocked: PHP runtime is unavailable.

## Work performed in this revision
- Removed the demo login endpoint/automatic Android fallback; new server-issued sessions use SHA-256 token digests and a one-hour expiry, while local Android session tokens are AES-GCM encrypted with an Android Keystore key.
- Disabled public registration until a one-time bootstrap is provided, added a basic per-IP/account login throttle, replaced simulated API state/actions with empty `NOT_CONFIGURED` state and 503 responses, and removed demo seed data from new installs.
- Ignored the old fake offline snapshot, removed the temporary download endpoint from both source copies, added deny rules for database/backup files to the supplied Nginx template, and kept `backend/work`/`backend/site` source synchronized.
- Removed the extracted live-database copy. Generated APKs remain in ignored build-output paths and are excluded from source control; the original upload remains unmodified.

Legacy raw server tokens in an existing deployment database are not deleted by this revision; they are no longer accepted by the new authentication code. A backed-up cleanup/rotation and the actual production Nginx verification remain mandatory. This revision is not a feature-complete 2.0 release.
