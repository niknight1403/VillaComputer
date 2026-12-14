# Android Autopilot control center

Open Mehr → Autopilot as an online administrator. Request a real optimization_audit job and reload the server list after a capable worker finishes. Open its validated review, approve planning or reject. A separate confirmation applies the reversible global file-analysis lease limit for eligible CPU/RAM proposals. Rollback and recent policy history use existing server endpoints. The screen does not use offline mutation queues or fabricate job results. Missing responses clear snapshots and require a fresh read. The server verifies revisions, report hashes and authorization. This is a native client for existing features, not an autonomous agent or a measured performance gain. JVM serialization/validation tests are included; device interaction and production acceptance remain outstanding.

## Read-only deployment preflight

Before installing the APK or using an administrator account, run
`python3 scripts/check_deployed_backend.py https://your-backend.example`.
The probe uses the same `api.php?route=` URLs as Android, follows no redirects,
and needs no credentials. It rejects a legacy health schema or a missing
protected Autopilot route. Passing confirms only the public compatibility
contract, not the deployed Git revision, live worker execution, authenticated
approval/rollback, or Android device acceptance.

## Local end-to-end verification

With PHP CLI and PDO SQLite installed, run `python3 tests/compute.py`. The two
independent test databases cover configurations with and without the legacy
shared-key option. The Autopilot test uses an individually enrolled Python worker
to run actual read-only measurements and checks the planning review over the
Android-compatible HTTP route. It does not manufacture a resource threshold
breach or change a policy. The policy mutation and rollback cases are verified
separately by the PHP test suite with controlled fixtures.

Before a hosting update: preserve a consistent, access-restricted SQLite backup
(including committed WAL transactions), verify a restore away from production,
then rehearse the update with the restored copy and the intended server rules.
Keep the backup outside the document root; never include it in a deploy archive.
A passing local run does not provide production or Android device acceptance.

### Snapshot and restore rehearsal

On the authorized SQLite host, store backup files on a private, persistent volume
outside every web root. Create private destination directories first (0700).
Use the hosting provider's encrypted volume or separately encrypt any exported
copy. The helper is an SQLite backup/restore check, not an encryption utility.

```sh
python3 scripts/sqlite_rollout_copy.py /private/current/app.db /private/vault/app-predeploy.db --web-root /site
python3 scripts/sqlite_rollout_copy.py /private/vault/app-predeploy.db /private/rehearsal/app.db --web-root /site --restore-sha256 <recorded-sha256>
```

Replace the placeholder with the reported SHA-256. Start an isolated instance
with `VC_DATA_DIR` pointing to the rehearsal directory, never the active directory.
The backup includes committed WAL data. A checksum mismatch, corruption,
a target in the web root, or an existing target prevents publication. This does
not authorize replacing the original database or a production rollout.

### Administrator account

For an empty database, use the existing one-time server bootstrap to create
`niknight1403` (or the chosen operator's account). Use a securely provided
password; never hardcode it in the app, share it in chat, or commit it.
Remove the bootstrap secret after setup. The bootstrap does not overwrite
users in a populated database.

For a populated database, verify the existing VillaComputer account belongs
to the intended administrator and record its local numeric ID. Its username
matching a GitHub handle is not proof of ownership. After deploying the
compatible backend and rehearsing a full restore, run this host-only tool
first in its default read-only mode:

```sh
python3 scripts/grant_local_admin.py /private/current/app.db --account-id LOCAL_NUMERIC_ID --username niknight1403
```

Only once the account identity and target database are confirmed, append
`--apply --backup /private/vault/before-admin-change.db --web-root /site`.
This requires a fresh backup path, changes only the matching account and
revokes its existing sessions. No person is assigned an administrator role
by a username match at login. Test a new sign-in after the change.

#### Erstes Anmelden in der Android-App

Auf einer leeren Instanz richtet der Hosting-Administrator einmalig
`VC_ADMIN_BOOTSTRAP_TOKEN` mit 32 zufälligen Bytes in Hexdarstellung ein.
Der erlaubte Benutzername ist standardmäßig `niknight1403` und kann
serverseitig über `VC_ADMIN_BOOTSTRAP_USERNAME` geändert werden. Den
Einrichtungscode nur über einen privaten, sicheren Kanal bereitstellen.

In der App unter **Einstellungen → Anmelden → Administrator erstmals einrichten**
den Namen, das gewünschte Passwort (12–72 UTF-8-Bytes) und den Code eingeben.
Nur der neue Passwort-Hash und die normale Sitzung bleiben gespeichert.
Danach genügt das gewählte Passwort bei der normalen Anmeldung. Den Bootstrap-Code
nach der Einrichtung serverseitig entfernen. Bei bestehenden Konten wird kein
Passwort überschrieben; dafür den regulären Konto-Prozess verwenden.
