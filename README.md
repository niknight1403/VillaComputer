# VillaComputer

## Infinity development candidate

The staged [Infinity roadmap and production gates](docs/infinity-roadmap.md) describe the incremental local MasterAgent, Tool Forge, local-only mesh and sandbox. The new authenticated tool-audit path is opt-in (`VC_KINDS=tool_forge_audit` on an enrolled worker with an explicitly configured `VC_WORKSPACE`); it reports detected tooling, not installation or successful builds. The [local MasterAgent CLI](docs/master-agent-infinity.md) uses persistent bounded read-only tasks. The separate [local mesh](docs/mesh-infinity.md) and [sandbox](docs/sandbox-infinity.md) remain unavailable until their runtime prerequisites pass. The Web control uses an explicitly entered administrator session token in memory and needs server `VC_CORS_ORIGIN` set to the exact authorized Web origin. The Infinity intake switch pauses new jobs; already running processes are not terminated by it. No production release or live-agent acceptance is implied.

Entwicklungsablauf, automatisierte Prüfungen und Grenzen der CI: [Automatisierte Entwicklungsprozesse](docs/autonomous-development.md).

## Diagnose eines verbundenen Rechners

Ein Admin kann über das Android-Dashboard einen Diagnoseauftrag einreihen.
Der nächste freie Python-Worker liefert die Anzahl logischer CPUs, den physischen
RAM in MiB (0 bei unbekanntem Wert), Plattform und Zeitstempel. Die Angaben
stammen vom Worker. Unter Linux misst der Worker zusätzlich die CPU-Auslastung über etwa 100 ms
und meldet MemAvailable in MiB, sofern /proc diese Daten bereitstellt.
Die Werte beziehen sich auf das sichtbare System und können von Containerlimits
abweichen. Nach 60 Sekunden ohne Meldung blendet die App die Auslastungswerte aus.
Allgemeine Jobs unter /api/v1/jobs und ausführbare Diagnoseaufträge unter
/api/v1/compute/jobs haben getrennte Warteschlangen.
Ein Auftrag ist 60 Sekunden reserviert. Danach kann ein anderer Rechner ihn
übernehmen. Unterstützt wird ausschließlich die fest definierte Diagnose.

### Lokal prüfen

PHP 8.2+ mit PDO SQLite und Python 3.10+ genügen. Im Projektstamm ausführen.

```sh
python3 -B -m unittest discover -s tests -p 'test_*.py' -v
python3 -B -m unittest discover -s worker
python3 tests/compute.py
```

Der letzte Befehl startet einen temporären PHP-Server auf der Loopback-Adresse
und führt zwei Diagnosen mit eigener SQLite-Datenbank aus. Dabei prüft er
Anmeldung, Sitzungssperre nach Logout, Ablehnung nicht erlaubter Aufträge
und die Übernahme eines abgelaufenen Auftrags. Die Datenbank wird danach gelöscht.

### Eigener Betrieb

1. Vor dem Update bestehende Daten sichern. PHP-FPM und Nginx müssen denselben
   Pfad /site für villacomputer/backend/site verwenden. Die Vorlage erwartet
   PHP-FPM auf 127.0.0.1:9000 und einen vorgeschalteten HTTPS-Endpunkt.
   Den Datenordner nur für den PHP-Prozess beschreibbar machen.
2. Für den Admin-Bootstrap 32 sichere Zufallsbytes als Hex erzeugen.
   VC_ADMIN_BOOTSTRAP_TOKEN nur für die Ersteinrichtung an PHP-FPM übergeben.
   Keine Schlüssel in App, Git oder Logs speichern.
3. Bei leerer Nutzerverwaltung einmalig POST /api/v1/auth/bootstrap mit
   dem Header X-VC-Bootstrap-Token und einem JSON-Objekt mit username und
   password (mindestens 12 Zeichen) senden. Anschließend den Bootstrap-Wert
   entfernen und PHP-FPM neu laden. Bestehende Konten vorher separat prüfen.
4. Im Android-Dashboard als Admin für jeden Rechner einen eigenen Einmalcode
   erstellen. Auf dem Rechner den Worker mit derselben ID anmelden.
5. In Android dieselbe Serveradresse wählen, als Admin anmelden, Diagnose
   anfordern und das Dashboard aktualisieren. Ohne laufenden Worker bleiben
   Aufträge in der Warteschlange.

Der allgemeine Synchronisationsdienst, KI-Inferenz und die Steuerung beliebiger
Prozesse bleiben deaktiviert. Ein grüner Testlauf bestätigt keine Live-Bereitstellung.

### Rechner mit Einmalcode verbinden

Auf Linux oder macOS im Projektstamm den HTTPS-Ursprung des eigenen Servers
als VC_BASE_URL exportieren. Die folgenden Befehle verwenden die ID pc-01.

```sh
export VC_WORKER_ID=pc-01
export VC_KEY_FILE="$HOME/.villacomputer/$VC_WORKER_ID.key"
mkdir -p -m 700 "$HOME/.villacomputer"
python3 worker/worker.py --enroll
python3 worker/worker.py --once
python3 worker/worker.py
```

Den zehn Minuten gültigen Code bei der verdeckten Eingabe eingeben. Der Worker
schreibt den Geräteschlüssel in eine neue private Datei mit Modus 0600.
Bei Neustarts genügt der letzte Befehl mit denselben drei Umgebungsvariablen.
Für einen Schlüsselwechsel zuerst den alten Worker stoppen, eine neue Einladung
erstellen und einen neuen Dateinamen wählen. Der alte Schlüssel verliert schon
bei Ausstellung der Einladung seine Gültigkeit. Ein Widerruf sperrt die ID
auch für den gemeinsamen Schlüssel. Eine erneute Einladung gibt sie wieder frei,
sobald der neue Code eingelöst wurde.

Bestehende Rechner mit VC_WORKER_KEY können weiterarbeiten, solange ihre IDs
keine eigene Einladung erhalten haben. Wer diesen gemeinsamen Schlüssel besitzt,
kann weiterhin neue IDs verwenden. Nach Umstellung aller Rechner VC_WORKER_KEY
aus der Serverkonfiguration entfernen und PHP-FPM neu laden. Neue Installationen
benötigen keinen gemeinsamen Schlüssel.

### Auftragsannahme steuern

Im Android-Dashboard können Administratoren die Auftragsannahme für jeden
Rechner einzeln pausieren und fortsetzen. Die Einstellung bleibt in SQLite
unter der Worker-ID gespeichert. Der Rechner meldet weiterhin seine Hardware
und darf einen bereits übernommenen Auftrag abschließen. Neue Aufträge
bleiben in der Warteschlange, bis ein freier, aktiver Rechner sie übernimmt.
Die Pause betrifft ausschließlich die Zuteilung von Aufgaben im Backend.
Sie ist kein Entzug des gemeinsamen Worker-Schlüssels.

Nach erfolgreichem Android-Build steht die Debug-APK im jeweiligen
GitHub-Actions-Lauf sieben Tage als Artefakt VillaComputer-debug bereit.

## Mobile Web-App

`pnpm install --frozen-lockfile`, `pnpm build`, `pnpm start`.

Bei einer HTTPS-Bereitstellung kann die Oberfläche über ein unterstütztes Browsermenü zum Startbildschirm hinzugefügt werden. Manifest, Standalone-Anzeige und PNG-Icons sind integriert. Der Installationsbutton erscheint nur, wenn der Browser einen nativen Installationsdialog anbietet. Kein Offline-Cache und keine native APK innerhalb der Web-App; die Oberfläche dokumentiert den Quellcode-Audit, nicht live verbundene Compute-Dienste.

Die GitHub Actions Mobile UI verification prüft den Produktionsbuild, TypeScript, fünf Bildschirmgrößen sowie Manifest und PNG-Icons.

## Experiential Labs: free-only LLM worker

The server-side Python adapter uses the documented https://api.experientiallabs.ai origin. Inject EXPLABS_API_KEY from an authorized server secret store (never in Android, Web, Git, job payloads or logs). No new vault is claimed. The default allowlist is gpt-6.3-astra:free,gpt-6-luna:free; actual availability is account-specific. Override only with exact approved :free IDs via VC_EXPLABS_MODELS. Every route must be returned by GET /v1/models with explicit zero integer values for all four price fields. Missing/unknown prices fail closed. Use a platform-funded, non-BYOK key and disable external paid provider keys. Missing usage cost or a nonzero cost halts the gateway; streaming explicitly requests final usage. Reported cost is in USD. No paid fallback, no payment verification or credit purchase.

Read-only catalog and account quota check: python3 worker/experiential.py --health
Explicit real minimal inference: python3 worker/experiential.py --probe
Real SSE probe: python3 worker/experiential.py --stream

Only use an already authorized, funded/verified as necessary, free-only account; card verification itself may cost money and is not automated. Health checks do not prove inference. Unit tests use isolated fixtures, not a live provider.

To enable the existing enrolled worker's llm_inference job kind, explicitly set VC_EXPLABS_ALLOW_DATA=1 after approving external processing of the job content. Add llm_inference to VC_KINDS. An admin can submit POST /api/v1/jobs with an ID, kind llm_inference, max_attempts 1 and payload containing messages, optional allowlisted model, stream boolean and optional OpenAI tool definitions. The provider result is stored in the existing job result; tool calls are returned as data, never automatically executed. Streaming is parsed on the worker; CLI emits deltas, the job API delivers the final result only. DOT UI/live streaming and multi-agent orchestration are not implemented by this increment. Cooldowns are process-local. Provider quota status is read via --health; missing quota/cost telemetry is not fabricated. The provider's :free contract and verified zero prices are the cost boundary. Do not send private source code or secrets without explicit approval of the provider's data policy.

Official references: https://docs.experientiallabs.ai/reference/list-models and https://docs.experientiallabs.ai/kb/free-models and https://docs.experientiallabs.ai/docs/account-api.

Manual live acceptance: after merging to main, add EXPLABS_API_KEY under GitHub Actions repository secrets and run the Experiential live acceptance workflow on main. It sends only a fixed synthetic test prompt to the real provider (not project data); no response body or account details are logged. It fails unless exact Astra Free is listed and both chat and SSE calls succeed at reported USD cost zero. It is not part of ordinary CI and never runs on pull requests.


### Explicit Astra on Experiential credits (not the free route)

For the exact model id gpt-6.3-astra, use the same gateway (base URL https://api.experientiallabs.ai/v1, server-side EXPLABS_API_KEY). Set VC_EXPLABS_ALLOW_CREDITS=1 only on an authorized worker that may spend existing credits; keep it unset for free-only operation. Enable external processing with VC_EXPLABS_ALLOW_DATA=1 and opt in to llm_inference in VC_KINDS. Submit an explicit model gpt-6.3-astra with max_attempts=1. The adapter checks the authenticated model list, pins an active public Experiential Cloud deployment from its authenticated provider list, disables gateway retry/fallback, preserves stream and tools, and verifies non-BYOK usage. A missing model in the payload still selects free routes, never the paid lane. Existing free policy is unchanged. Set a spend cap in the Experiential dashboard before enabling the paid worker; the adapter does not implement a monetary cap or buy credits.

Single authorized credit acceptance: after merge to main, configure the GitHub Actions secret EXPLABS_API_KEY and manually run the Experiential Astra credits probe workflow on main. It issues one small completion (128 output-token cap), prints actual text, model, provider, usage and reported USD cost. No paid probe on push or PR. For local execution with the secret injected by your secret manager: VC_EXPLABS_ALLOW_CREDITS=1 python3 worker/experiential.py --credits-probe. A zero charge can reflect a promotion; non-BYOK alone does not prove a credit deduction. No live result is claimed until the probe actually succeeds.

Astra credit jobs are single-attempt at the backend and worker boundaries. Restart and dead-letter requeue are refused for the exact credit model, even after a transient error. A new job ID requires a deliberate new submission after reconciling provider usage. This does not guarantee provider-level exactly-once billing; a lost response may have already consumed credits. Free jobs retain normal retry behavior.

### Read-only optimization audit

The worker supports the opt-in kind `optimization_audit` in VC_KINDS. An administrator can create a job using the existing authenticated POST /api/v1/jobs endpoint, for example:

```json
{"id":"optimization-001","kind":"optimization_audit","max_attempts":1,"payload":{"rules":["cpu_pressure","memory_pressure","disk_pressure"]}}
```

The report contains observed CPU, host available RAM, and workspace filesystem free space when available. It evaluates only the three hard-coded rules, records unavailable metrics honestly, and marks suggestions as requiring review. Results are stored via the existing job API and can be retrieved through GET /api/v1/jobs/{id}. No automatic configuration change, file deletion, external model call, approval execution or rollback engine is implemented. No retail data or APK binaries are included. See docs/cartpulse-integration-audit.md.

### Optimization review API (planning only)

GET /api/v1/jobs/{id}/optimization-review previews validated triggered rules from a successful optimization_audit report (owner/admin). POST to the same endpoint is admin-only and accepts exactly rule, decision (approved_for_planning or rejected), report_hash. The report hash binds the decision to the original immutable result. SQLite stores one decision per rule, reviewer ID and timestamp, including idempotent identical replay. Conflicting decisions require a new audit rather than overwriting history. A separate additive table is created on first use; no existing job rows are altered. The approval is for planning, never for execution. No configuration change, rollback runtime or mobile approval screen is implemented. No provider calls.

### Reversible scheduler optimization

An administrator can inspect GET /api/v1/jobs/optimization-policy. The initial limit is null (existing unrestricted file_analysis admission). After a fresh (at most 15 minutes old) optimization_audit with an approved CPU or memory planning proposal, an administrator can explicitly POST action=apply, expected_revision, job_id, rule and report_hash. This sets the global file_analysis lease limit to 1. Both ordinary claims and direct lease events enforce it. Existing work is not interrupted; unrelated kinds including diagnostics and LLM inference are unaffected. This is a conservative global admission restriction, not a per-host tuning claim. POST action=rollback with expected_revision restores the prior limit and appends a durable history record. The policy does not prove a performance improvement or enforce actual process concurrency if leases expire. No arbitrary changes, OS commands, file deletion or external costs. Mobile control UI remains open.

### Worker performance and intake control

GET /api/v1/jobs/worker-performance is admin-only. It exposes up to 100 registered workers, fresh reported host CPU/RAM, pause state, current generic lease count and observed lease/completion/retry events over the last 24 hours. Counts describe events, not unique jobs or quality; expiry events without worker identity are not attributed. Missing/stale metrics are null, not zero. The existing compute intake pause now also prevents new generic claims and direct lease events; it does not stop work already running. Optionally set server-side VC_RESOURCE_AWARE_DISPATCH=1 to defer file_analysis on fresh reported CPU >=90% or available host RAM <=10%. Audits and other job kinds retain existing routing. Stale or missing measurements do not impose an indefinite block. This is worker-level admission, not a multi-agent LLM orchestrator or verified speedup. Disable the flag to revert pressure admission; pause remains authoritative. No extra inference or infrastructure.
