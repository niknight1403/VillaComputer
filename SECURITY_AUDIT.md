# Security audit — VillaComputer backup

## Critical / high findings
- **Demo administrator path:** `backend/work/lib/auth.php` created `operator` with a hard-coded password; `backend/work/lib/router.php` exposed `/api/v1/auth/demo`. Android called it automatically on first launch and after HTTP 401. Remove this path and revoke any associated sessions/accounts in the actual deployment.
- **False production state:** `lib/schema.php` and `SeedData.kt` supplied fabricated nodes, GPU details, provider quotas, running jobs, checkpoints, evaluations, tunnel state, and alerts. `lib/router.php` returned random telemetry and accepted actions as completed without a real worker/provider.
- **Runner credential exposure:** runner registration generated low-entropy-looking tokens, stored them in application tables, returned them in API snapshots, and wrote them to logs. Never use these seed tokens; remove/rotate any real credentials in the live deployment.
- **Temporary backup endpoint:** `download.php` is token-protected but contains a reusable hash/expiry and searches several paths. Remove it from all deployed copies and invalidate the download secret; the source backup itself includes a live SQLite database with password hashes.
- **Database exposure:** `data/app.db` is beneath the application tree. The supplied Nginx file has no database/backup deny rule and appears to be a static template, so effective production protection is NOT_VERIFIED. Restrict `.db`, SQLite WAL/SHM, backup/ZIP, and dotfiles at the actual edge and place private data outside the document root where deployment permits.
- **Auth design:** backend tokens are stored raw in SQLite with a 30-day lifetime; no refresh-token rotation, device revocation endpoint, rate limit, bootstrap secret, or role enforcement is present in the observed routes. Android stores bearer tokens in ordinary SQLite. Both require remediation.
- **Authorization:** authenticated state and mutations are not filtered by user/resource ownership; account isolation and role-based policy are NOT_IMPLEMENTED.
- **CORS (archive):** backend sent `Access-Control-Allow-Origin: *`. The working source now requires an exact `VC_CORS_ORIGIN` match; configure and verify it at the real deployment before enabling browser clients.

## Sensitive backup handling
The uploaded ZIP includes a site SQLite database and generated APKs. The extracted database copy was removed. APKs remain in ignored Android build-output paths and are excluded from source control; deletion of these large artifacts could not be confirmed. The original uploaded ZIP remains the user's source. Do not publish the archive or database. Rotate any passwords/API tokens that may have been present in the live database or logs. This workspace cannot access or rotate the production host, provider credentials, user passwords, signing keys, or download token; that external step remains required.

## Remediation in the working tree
The demo endpoint now returns HTTP 410 and its Android automatic-login/fallback code and UI button are removed. New session tokens are stored server-side as SHA-256 digests (one-hour expiry) and Android stores session tokens encrypted with an AES-GCM key in Android Keystore. New backend state is empty until real integrations exist; unsupported mutation endpoints return HTTP 503, new schema initialization no longer seeds fictitious accounts/telemetry, and old fake cached snapshots are ignored. Registration is deliberately disabled pending a secure one-time bootstrap. A basic per-IP/account login throttle is present. The temporary download endpoints were removed from both code copies; supplied Nginx templates now deny database, WAL/SHM, archive, key, and APK paths.

## Remaining high risks
Legacy raw tokens in an existing production database are not removed by this source change and need a verified backup-and-rotation procedure. There is no admin bootstrap, refresh-token rotation, account/resource isolation, complete role policy, or live hosting configuration verification. New users cannot register until bootstrap is safely implemented. Nginx rules are only a template, not proof of the deployed edge configuration.

## Verification status
Static source review only. PHP runtime and effective deployment config are unavailable in this environment; no production requests, credential revocations, live inference, or worker operations were performed. Android Gradle tests could not start because Java/JAVA_HOME is unavailable. The web TypeScript check and responsive preview verification passed. Release remains BLOCKED.

## Worker enrollment update

Local PHP and Python integration tests cover expiry, code reuse, key rotation,
worker identity binding, revocation and rejection of results from obsolete leases.
A new invitation or revocation returns unfinished diagnostics to the queue.
Diagnostics may run twice. No remote process termination is implied.
The optional shared key still authorizes unreserved IDs. Remove it after migration.
Worker credentials are bearer secrets. Protect the server and worker accounts
and use TLS. Production configuration and device behavior remain unverified.
