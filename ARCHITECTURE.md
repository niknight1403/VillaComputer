# VillaComputer architecture — observed and target boundaries

## Current implementation (observed)
```text
Android Jetpack Compose app
  ├─ VillaViewModel / VillaRepository
  ├─ OkHttp JSON client → PHP route dispatcher
  └─ SQLite offline snapshot + mutation queue
PHP 8.2 API
  ├─ auth.php / router.php / schema.php / db.php
  └─ SQLite WAL database
```

The `backend/work` and `backend/site` source trees are currently identical except for the site-only data directory. Keep one reviewed canonical source and deploy/copy it through an explicit release process; never hand-edit one copy independently. The extracted site database is excluded from this project to avoid copying personal data or credential hashes into source control.

## Target boundary (not implemented unless marked in the feature matrix)
- **Control plane:** PHP API may remain the compatibility surface for current Android clients; it is not currently a real compute orchestrator.
- **Execution plane:** a separate, narrowly scoped worker service can be considered only after its authenticated enrollment, leases, resource limits, audit events, and process isolation are designed and tested. Do not expose arbitrary shell execution or public worker endpoints.
- **LLM boundary:** provider adapters must be explicitly configured and secrets kept server-side; route health requires an actual successful inference. No configured provider currently exists.
- **Persistence:** SQLite is the current single-instance database. Avoid a data migration until a separately verified backup/restore and forward-only migration plan exist.
- **Client secrets:** New Android auth tokens use an Android Keystore-backed AES-GCM envelope. Legacy plaintext cache entries are invalidated when read, requiring fresh login; no account/snapshot data is deleted.
- **Web UI:** the current Next.js project is an audit/control-status surface, not evidence of a connected live control plane.

## Deployment invariants
1. A node is ONLINE only after a recent, authenticated worker heartbeat.
2. Job progress comes from worker events, never client-side timers or optimistic state.
3. An operation is successful only after an authoritative runtime acknowledgement.
4. Missing credentials/providers/workers are shown as NOT_CONFIGURED or BLOCKED.
5. Migrations preserve a restorable backup and are tested against a copy before production.
