# Automatisierte Entwicklungsprozesse

VillaComputer führt Qualitätsprüfungen automatisch bei Pushes und Pull Requests aus. Die Workflows prüfen den Code und bauen überprüfbare Artefakte. Sie schreiben keine Korrekturen zurück in den Quellcode und treffen keine Freigabeentscheidung.

## Welche Workflows laufen

### VillaComputer checks

Datei: `.github/workflows/compute.yml`

Der Workflow startet bei jedem Push, bei jedem Pull Request und bei manueller Ausführung über GitHub Actions. Er enthält diese Prüfungen:

1. Vergleicht die produktive PHP-Site mit der Arbeitskopie. Laufzeitdaten und Testdateien sind vom Vergleich ausgeschlossen.
2. Führt `php -l` für alle PHP-Dateien aus.
3. Startet die PHP-Backend-Suiten für Authentifizierung, Dashboard, Job-Routen und Job-Zustand.
4. Führt alle Python-Worker- und Hilfstests aus.
5. Startet `tests/compute.py`. Dieser Test fährt lokal einen temporären PHP-Server mit einer isolierten SQLite-Datenbank hoch.
6. Baut PHP-Site und Python-Worker reproduzierbar aus dem geprüften Git-Commit. Prüft Revision, Paketinhalt und SHA-256-Prüfsummen und führt den Compute-Integrationstest erneut mit den gebauten Paketen aus.
7. Baut die Android-App, führt Android-Unit-Tests aus und prüft die Debug-APK samt Identitäts- und Signaturnachweis.

Bei jedem Pull Request, bei Pushes auf `main` und bei manueller Ausführung läuft zusätzlich der Android-Emulator-Smoke-Test. Er installiert die frische Debug-APK offline in einem Emulator, startet die App und prüft den sichtbaren Dashboard- und Offline-Zustand. Der Job kontrolliert außerdem Einstellungen und App-Abstürze. Er speichert den Prüfnachweis als Artefakt.

Die geprüften PHP-Pakete, Android-Testberichte, APK und Prüfnachweise stehen je nach Artefakt sieben Tage im jeweiligen GitHub-Actions-Lauf bereit. Die APK ist ein Debug-Build, kein signierter Produktionsrelease.

### Mobile UI verification

Datei: `.github/workflows/mobile-ui.yml`

Der Workflow läuft bei Pull Requests und Pushes auf `main`, wenn Web-App-, Komponenten-, Smoke-Test-, Paket- oder Workflow-Dateien betroffen sind. Er kann auch als wiederverwendbarer Workflow oder manuell gestartet werden.

Er verwendet Node.js 22 und pnpm 9.15.9. Er installiert Abhängigkeiten mit `pnpm install --frozen-lockfile`, führt TypeScript und ESLint aus und baut die Next.js-Produktion. Danach startet er die Produktion lokal und prüft die Oberfläche mit Playwright in fünf Bildschirmgrößen. Dabei werden auch Manifest und Icons geprüft.

## Lokale Prüfungen vor einem Push

Voraussetzungen sind PHP mit PDO SQLite, Python, Node.js 22, Corepack und pnpm 9.15.9. Für Android-Tests werden außerdem Java 17 und ein Android-SDK benötigt.

Im Projektstamm ausführen:

```sh
# PHP-Syntax, Backend-Tests und Spiegelung der PHP-Site prüfen
find villacomputer/backend/site -name '*.php' -print0 | xargs -0 -n1 php -l
bash villacomputer/backend/work/tests/run_all.sh
diff -qr --exclude=data --exclude=tests villacomputer/backend/{site,work}

# Python-Helfer, Worker und PHP/SQLite-Integration
python3 -B -m unittest discover -s tests -p 'test_*.py' -v
python3 -B -m unittest discover -s worker -v
python3 tests/compute.py

# Web-App
corepack pnpm install --frozen-lockfile
corepack pnpm lint
corepack pnpm exec tsc --noEmit
corepack pnpm build

# Android, aus dem Android-Projektordner
cd villacomputer/android
./gradlew --no-daemon --max-workers=2 testDebugUnitTest assembleDebug
```

`tests/compute.py` startet einen temporären Server nur auf Loopback und verwendet eine eigene Testdatenbank. Die Datenbank wird nach dem Test entfernt. Die Web-UI-Browserprüfung wird am vollständigsten durch den GitHub-Workflow ausgeführt, weil dieser Playwright und Chromium in einer isolierten Umgebung installiert.

## Pull-Request-Ablauf

1. Änderungen auf einem Arbeitsbranch erstellen und pushen.
2. Einen Pull Request nach `main` öffnen.
3. Die passenden GitHub-Actions-Prüfungen abwarten. Ein fehlgeschlagener Schritt wird im zugehörigen Workflow-Lauf mit Protokoll angezeigt.
4. Fehler im Branch beheben und erneut pushen. Der Push startet die Prüfungen erneut.
5. Erst nach fachlicher Prüfung und grünen Prüfungen in `main` übernehmen.

Die Workflows besitzen für die regulären Prüfjobs nur Leserechte auf Repository-Inhalte. Der Backend- und Android-Workflow erzeugt Prüfartefakte. Er verändert den Quellcode nicht und führt keine automatischen Reparatur-Commits aus.

## Grenzen der Automatisierung

Die Prüfungen belegen, dass definierte Tests und Builds für den geprüften Commit bestanden haben. Sie beweisen nicht, dass ein Produktivserver, ein separater Worker, TLS, Datenbank-Backups oder externe Provider korrekt funktionieren. Live-Providerprüfungen benötigen eigene Zugangsdaten und sind separate manuelle Workflows. Kostenpflichtige Provider-Aufrufe werden nicht durch die normale Testpipeline gestartet.

Der aktuelle `main`-Branch hat keine GitHub-Branch-Protection-Regel. Damit sind die grünen Statusprüfungen derzeit nicht technisch als Merge- oder Push-Voraussetzung erzwungen. Direktes Pushen nach `main` ist möglich. Für einen streng kontrollierten Prozess muss eine Repository-Regel eingerichtet werden, die erforderliche Statuschecks und Pull Requests vorschreibt.

Die Workflows sind CI- und Qualitätsautomatisierung. Sie erzeugen keine autonomen Produktänderungen, wählen keine Aufgaben aus, genehmigen keine Pull Requests und deployen nicht aufgrund eines bestandenen Tests selbstständig auf einen Produktionshost. Separate Hosting-Integrationen können eigene Deployment-Regeln haben.

## Fehlerdiagnose

- **Frozen Install schlägt fehl:** Prüfen, dass Corepack pnpm 9.15.9 verwendet und `package.json` sowie `pnpm-lock.yaml` gemeinsam geändert wurden.
- **PHP-Tests schlagen fehl:** PHP muss PDO SQLite geladen haben. Die CI installiert `php-cli` und `php-sqlite3` selbst.
- **Android-Build schlägt fehl:** Zuerst Gradle- und SDK-Versionen sowie die Testberichte im Job `android` prüfen.
- **Emulatorprüfung fehlt:** Der Job läuft bei Pull Requests, Pushes auf `main` und bei manuellem Start. Auf anderen Feature-Branch-Pushes wird er übersprungen.
- **Web-Browserprüfung schlägt fehl:** Playwright-Protokoll und den Serverlog im Job `mobile` prüfen. Lokal kann TypeScript, Lint und Produktionsbuild separat ausgeführt werden.
