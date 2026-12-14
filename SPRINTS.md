# VillaComputer – 10 Sprints

Grundlage: AUTONOMOUS_TASKS.json, FEATURE_MATRIX.json und SECURITY_AUDIT.md. Jeder Sprint hat ein prüfbares Ergebnis. Sprints, die einen Live-Server, echte Zugangsdaten, einen angemeldeten Worker oder einen Provider brauchen, sind als **[EXTERN]** markiert. Diese werden nur lokal vorbereitet und nicht als erledigt gemeldet.

| # | Sprint | Status | Prüfung |
|---|---|---|---|
| 1 | Job-Berechtigungen: Abbruch/Neustart nur für Admin | ERLEDIGT | `tests/job_routes_test.php` (18 Prüfungen) |
| 2 | Jobs anlegen: Route `POST /api/v1/jobs` für Admins, Start als QUEUED | ERLEDIGT | `tests/job_routes_test.php`: 201/403/409/422 geprüft |
| 3 | Ownership-Modell: Jobs bekommen `owner_user_id`, Liste nach Besitzer gefiltert | ERLEDIGT | `tests/job_routes_test.php`: Operator sieht nur eigene Jobs, Admin alle |
| 4 | Worker-Enrollment (Entwurf): Einmal-Schlüssel, Worker-ID, Schema in `docs/` | OFFEN | Schema-Datei plus Validierungstest, kein Live-Worker [EXTERN] |
| 5 | Heartbeat und Lease-Verlängerung im Store, lokal getestet | ERLEDIGT | `tests/job_state_test.php`: Heartbeat-Verlängerung, fremder Worker, Ablauf |
| 6 | Worker-Ereignisse hinter Worker-Authentifizierung, bisher 503 bleibt bis dahin | OFFEN | Test: falscher Schlüssel 401, gültiger Schlüssel akzeptiert [EXTERN] für echten Worker |
| 7 | LLM-Routing-Adapter: Konfiguration nur über Umgebungsvariablen, Geheimnisse nie in Antworten | OFFEN | Tests mit Fake-Server, Geheimnis taucht in keiner Antwort auf [EXTERN] für echte Inferenz |
| 8 | Token-Härtung: Rotation, Ablauf, Widerruf bei Passwortwechsel, mit Tests | TEILWEISE | `tests/auth_test.php` (12): Ablauf, Widerruf, Hash-Speicherung. Passwortwechsel-Route gibt es nicht; `auth_revoke_all_for_user()` ist bereit |
| 9 | Test-Runner und Parität: ein Befehl führt alle PHP-Tests aus, `backend/site` wird mit `backend/work` verglichen | ERLEDIGT | `tests/run_all.sh` grün; `tests/parity_report.sh` (nur Lesezugriff) |
| 10 | Nachweis-Dokumentation: `PROJECT_STATE.md`, `FEATURE_MATRIX.json` mit Test-Belegen aktualisieren, Release-Gate neu bewerten | OFFEN | Jede Zeile hat einen Beleg; Gate bleibt BLOCKED, solange [EXTERN]-Punkte offen sind |

## Sprint-Details

### 1. Job-Berechtigungen (ERLEDIGT)
- Abbruch und Neustart nur für Rolle `admin` (403 für andere).
- Fertig, wenn: Operator-Anfrage 403 liefert und der Job unverändert bleibt.

### 2. Jobs anlegen
- Route `POST /api/v1/jobs` (nur Admin) legt einen Job als QUEUED an, mit Maximum an Versuchen.
- Fertig, wenn: 201 mit Job-Daten, Zähler im Zustand steigen, Eingaben validiert (422).
- Nicht enthalten: Ausführung. Die startet erst, wenn ein Worker existiert.

### 3. Ownership
- Neue Spalte `owner_user_id` in `jobs`. Alte Zeilen (falls vorhanden) bekommen keinen Besitzer und sind nur für Admins sichtbar.
- Fertig, wenn: Operator sieht nur eigene Jobs, Admin sieht alle.

### 4. Worker-Enrollment (Entwurf) [EXTERN]
- Schema-Dokument unter `docs/worker-enrollment.md`: Einmal-Schlüssel mit Ablauf, Worker-ID, Heartbeat-Intervall.
- Fertig, wenn: Validierungsfunktion mit Tests für abgelaufene und wiederverwendete Schlüssel existiert. Ein echter Worker wird nicht angebunden.

### 5. Heartbeat und Lease-Verlängerung
- Neue Funktion `JobStore::heartbeat()` verlängert den Lease nur für den Halter.
- Fertig, wenn: Tests für Verlängerung, Ablauf nach Frist und abgewiesenen fremden Worker laufen.

### 6. Worker-Authentifizierung [EXTERN]
- Ereignisroute prüft einen Worker-Schlüssel (Hash in der Datenbank, nicht im Klartext).
- Fertig, wenn: lokale Tests für falschen und richtigen Schlüssel grün sind. Die Route bleibt 503, solange kein Worker eingerichtet ist.

### 7. LLM-Routing-Adapter [EXTERN]
- Adapter liest Endpunkt und Schlüssel nur aus Umgebungsvariablen. Ohne Konfiguration: NOT_CONFIGURED.
- Fertig, wenn: Tests gegen einen lokalen Fake-Server laufen, und das Geheimnis taucht in keiner Antwort und keinem Log auf. Echte Inferenz gilt erst als bestanden, wenn der Nutzer einen Provider freigibt.

### 8. Token-Härtung
- Tests für Ablauf, Widerruf bei Passwortwechsel und abgelehnte Token nach Logout.
- Fertig, wenn: `tests/auth_test.php` grün ist. Bereinigung alter Klartext-Tokens in einer echten Datenbank bleibt manuell und mit Sicherung [EXTERN].

### 9. Test-Runner und Parität
- `tests/run_all.sh` führt alle Tests aus und endet mit Exit-Code ungleich 0 bei einem Fehler.
- Paritätsbericht: Liste der Dateien, die in `backend/work` und `backend/site` unterschiedlich sind.
- Fertig, wenn: Skript grün und Bericht ohne unerwartete Abweichungen. `backend/site` wird nicht geschrieben, nur verglichen.

### 10. Nachweis-Dokumentation
- `PROJECT_STATE.md` und `FEATURE_MATRIX.json` bekommen je Zeile einen Beleg (Testdatei oder Befehl).
- `RELEASE_GATE.json` bleibt BLOCKED, solange [EXTERN]-Punkte offen sind.
- Fertig, wenn: keine Zeile ohne Beleg steht.
