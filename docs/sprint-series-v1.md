# VillaComputer: Entwicklungsserie 001–100

Die Serie beginnt auf Main nach PR #17. Ein Sprint zählt erst, wenn die
Änderung und ihr Nachweis am exakten Commit geprüft und integriert sind.
Ein fehlgeschlagener oder blockierter Lauf erhöht den Stand nicht. Die
laufende Nummer dient nur dieser Serie; frühere Sprints bleiben unverändert.

## 001 – Betriebswerkzeuge in der CI abnehmen

Die Python-Regressionstests für HTTPS-Kompatibilitätsprüfung, SQLite-Sicherung
und Wiederherstellung sowie lokale Administratorverwaltung werden im
Backend-Workflow ausgeführt. Sie benötigen weder Produktionszugriff noch
Provider-Schlüssel. Lokal reproduzieren:

    python3 -B -m unittest discover -s tests -p 'test_*.py' -v

Nachweis 001: [PR #18](https://github.com/niknight1403/VillaComputer/pull/18),
[Main-CI](https://github.com/niknight1403/VillaComputer/actions/runs/49291352165).
Beide Jobs waren am integrierten Commit grün; die zehn zusätzlichen Tests wurden
tatsächlich ausgeführt.

## 002 – Reproduzierbares PHP-Site-Paket

Die CI baut die ZIP-Datei zweimal aus derselben vollständigen Commit-ID,
vergleicht beide Dateien bytegenau, prüft SHA-256 und startet die tatsächliche
PHP/SQLite-Anwendung aus einer frisch entpackten Kopie. Nur die geprüfte Site und
die Prüfsumme werden als Artefakt abgelegt. Das Paket enthält weder Datenbank
noch Worker, Zugangsdaten oder Software-Updates für Endgeräte. Die Quelle ist
eine explizite Liste von Git-Blobs aus dem Commit, nicht der lokale Arbeitsbaum.

Nachweis 002: [PR #19](https://github.com/niknight1403/VillaComputer/pull/19),
[Main-CI](https://github.com/niknight1403/VillaComputer/actions/runs/49292015349).
Das Main-Artefakt wurde separat heruntergeladen; beide Prüfsummen und alle
15 Paketdateien wurden unabhängig gegen Git kontrolliert.

## 003 – Offline-Prüfung vor dem Entpacken

Eine heruntergeladene Site lässt sich ohne Netzwerk lesen und prüfen. Das
Werkzeug benötigt die erwartete volle Commit-ID und SHA-256 aus einer
vertrauenswürdigen, getrennt erhaltenen Quelle:

    python3 -B -m scripts.verify_backend_bundle VillaComputer-site.zip --sha256 <SHA-256> --revision <Commit-ID>

Das Werkzeug prüft Integrität, Manifest und Dateiliste, dekomprimiert nicht
und installiert nichts. Es ersetzt keine Signatur und bestätigt weder
Hosting-Konfiguration noch Live-Betrieb. Dieselbe Prüfung läuft vor dem
Entpacken in der CI.

## Nächster Kandidat

004: Verständliche App-Kompatibilitätsanzeige für veraltete Backend-Versionen,
ohne Zugangsdaten zu übertragen oder den Live-Server zu ändern.

Ein grüner Test ersetzt keinen Live-Rollout, kein Backup der Live-Datenbank
und keine signierte Produktions-APK. Die Hosting-Freigabe bleibt separat.
