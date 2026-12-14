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

## Nächster Kandidat

002: Prüfen, ob ein Release-Paket deterministisch aus einem exakten Commit
gebaut, unabhängig gehasht und in einem frischen lokalen Arbeitsordner
gegen die echte PHP/SQLite-Anwendung verifiziert werden kann.

Ein grüner Test ersetzt keinen Live-Rollout, kein Backup der Live-Datenbank
und keine signierte Produktions-APK. Die Hosting-Freigabe bleibt separat.
