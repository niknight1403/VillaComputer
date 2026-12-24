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

Nachweis 003: [PR #20](https://github.com/niknight1403/VillaComputer/pull/20),
[Main-CI](https://github.com/niknight1403/VillaComputer/actions/runs/49292766840).
16 Betriebstests und die Offline-Prüfung am integrierten Commit waren grün.

## 004 – Android-Verbindungstest erklärt ältere Serverversionen

Unter Einstellungen zeigt der Verbindungstest, ob das Backend erreichbar ist
und welches Schnittstellenschema es meldet. Bei Schema 1.1 erscheint ein
konkreter Hinweis auf das notwendige Update. Die Prüfung sendet keine
Zugangsdaten. Sie behauptet weder eine erfolgreiche Anmeldung noch verfügbare
Worker. Alte Ergebnisse verschwinden beim Wechsel der Serveradresse.

Nachweis 004: [PR #21](https://github.com/niknight1403/VillaComputer/pull/21),
[Main-CI](https://github.com/niknight1403/VillaComputer/actions/runs/49293687840).
Android-Unit-Tests und Debug-APK-Build waren grün; kein Geräte- oder Live-Test.

## 005 – Android meldet fehlerhafte Backend-Antworten verständlich

Der öffentliche Verbindungstest unterscheidet HTTP-Fehler, Weiterleitungen,
fehlendes JSON, abgeschnittene Antworten und überschrittene Größenlimits.
Er zeigt keine Antwortinhalte oder Weiterleitungsziele aus Fehlermeldungen an.
Ein Loopback-Test prüft, dass auf eine tatsächliche 302-Antwort keine zweite
Anfrage folgt. Die Android-CI legt die gezielten Testergebnisse als XML ab.

Nachweis 005: [PR #22](https://github.com/niknight1403/VillaComputer/pull/22),
[Main-CI](https://github.com/niknight1403/VillaComputer/actions/runs/49294872736).
Beide Jobs waren am integrierten Commit grün; die Verbindungstests werden
separat als XML-Artefakt gespeichert.

## 006 – Verbindungstest auf schmalen Android-Displays

Prüfen und Synchronisieren stehen untereinander, nutzen die verfügbare Breite
und haben mindestens 48 dp hohe Schaltflächen. Der Ergebnistext darf umbrechen
und wird über eine höfliche Live-Region für Bildschirmleser angekündigt.
Ein Compose-Layouttest prüft bei 280 dp und großer Schrift Anordnung,
Bedienflächen und die Semantik des Statusbereichs. Ein zweiter Test prüft,
dass eine laufende Prüfung nicht erneut gestartet werden kann.

Nachweis 006: [PR #24](https://github.com/niknight1403/VillaComputer/pull/24),
[Main-CI](https://github.com/niknight1403/VillaComputer/actions/runs/49299563678).
Zwei Layouttests zusätzlich zu sechs Verbindungstests im XML bestätigt,
beide Main-Jobs und der Debug-APK-Build grün.

## 007 – Serveradresse einfacher bearbeiten

Ein kurzer Feldtitel lässt mehr Platz bei großer Schrift. Ein eigener
Hinweis erklärt das benötigte Adressformat. Die Android-Tastatur ist auf
URLs eingestellt und korrigiert Hostnamen nicht automatisch. „Weiter“
wechselt lediglich zum Gerätenamen: Speichern und Verbindungstest erfolgen weiterhin
erst nach Betätigung der gesonderten Schaltfläche.

Nachweis 007: [PR #25](https://github.com/niknight1403/VillaComputer/pull/25),
[Main-CI](https://github.com/niknight1403/VillaComputer/actions/runs/49326231396).
Neun Android-Verbindungstests im Branch-XML bestätigt; beide Main-Jobs grün.

## 008 – Ungültige Serveradressen vor dem Speichern abfangen

Prüfen und Synchronisieren validieren dieselbe HTTPS-Serveradresse lokal.
Ungültige Eingaben bleiben im Feld, werden nicht gespeichert und lösen
keine Anfrage aus. Eine abgelehnte Änderung während einer Anmeldung startet
auch keine Synchronisierung gegen den alten Server. Der Android-Test prüft
die Reihenfolge und weist die Nichtausführung der Callbacks nach.

Nachweis 008: [PR #26](https://github.com/niknight1403/VillaComputer/pull/26),
[Branch-CI](https://github.com/niknight1403/VillaComputer/actions/runs/49327126507)
und [Main-Regression](https://github.com/niknight1403/VillaComputer/actions/runs/49333884782)
auf einem Nachfolger mit den Adressprüfungen.

## 009 – Verlässliche Abmeldung vor einem Serverwechsel

Die App löscht die lokale Anmeldung auch dann, wenn der bisherige Server
nicht erreichbar ist. Einen serverseitigen Widerruf meldet sie nur, wenn
der Server ihn bestätigt. Während die Abmeldung läuft, ist ein zweiter
Abmeldeversuch über die Schaltfläche gesperrt. Tests unterscheiden Offline-
Fehler, abgelehnte und bestätigte Widerrufe sowie eine fehlende lokale Sitzung.

Nachweis 009: [PR #30](https://github.com/niknight1403/VillaComputer/pull/30),
[Main-CI](https://github.com/niknight1403/VillaComputer/actions/runs/49350959154).
Backend und Android waren am integrierten Commit grün; 17 Android-
Verbindungstests wurden aus dem separaten Branch-Artefakt bestätigt.

## 010 – Blockierten Serverwechsel am Eingabefeld erklären

Ein abgewiesener Wechsel zeigt den nächsten Schritt an der Serveradresse.
Weder Verbindungstest noch Synchronisierung starten bei abgewiesenen
Einstellungen. Eine explizite Abmeldung entfernt den überholten Hinweis,
lässt die eingetippte Adresse aber stehen. Erst ein neuer Klick speichert
die Adresse und führt die gewählte Aktion aus.

Nachweis 010: [PR #31](https://github.com/niknight1403/VillaComputer/pull/31),
[Main-CI](https://github.com/niknight1403/VillaComputer/actions/runs/49355497021).
Backend und Android waren am integrierten Commit grün; 18 Android-
Verbindungstests wurden aus dem separaten Branch-Artefakt bestätigt.

## 011 – Android-Serverwechsel mit echtem HTTPS-Timeout prüfen

Der Einstellungs-Test verwendet zwei isolierte HTTPS-Server. Er prüft,
dass ein blockierter Wechsel keinen Server kontaktiert, der Entwurf die
lokale Abmeldung übersteht und der neue Server nur auf ausdrücklichen
Klick abgefragt wird. Die erste Verbindung wartet tatsächlich vergeblich
auf eine Antwort; ein zweiter Klick liefert eine gültige Statusantwort.
Beide Anfragen müssen ohne Anmeldedaten bleiben. Kontostatus und Abmeldung
sind in diesem Oberflächentest lokal gesteuert; weder Produktions-Login
noch Prüfung auf einem physischen Android-Gerät werden damit nachgewiesen.

Nachweis 011: [PR #32](https://github.com/niknight1403/VillaComputer/pull/32),
[Branch-CI](https://github.com/niknight1403/VillaComputer/actions/runs/49356274525)
und [Main-CI](https://github.com/niknight1403/VillaComputer/actions/runs/49357179151).
Das Branch-Artefakt bestätigt 18 Android-Verbindungstests ohne Fehler.

## 012 – Railway-Beta: Serververtrag und Build-Revision getrennt prüfen

Ein von Railway aus GitHub gebautes Image kann seine vollständige
Build-Revision aus der im Image abgelegten Markierungsdatei melden.
Der vorhandene rein lesende HTTPS-Check unterscheidet einen kompatiblen
Server von einem bestätigten konkreten Build. Für die strengere Prüfung
die erwartete SHA getrennt aus dem freigegebenen Deployment beziehen:

    python3 -B scripts/check_deployed_backend.py <HTTPS-Adresse> --expected-revision <vollständige-Git-SHA>

Fehlt die Revision, ist sie ungültig oder weicht sie ab, endet dieser Modus
mit Fehler. Ohne Soll-Revision prüft das Werkzeug nur den Serververtrag.
Es prüft weder eine Anmeldung noch die Ausführung eines Worker-Auftrags.
Ein neues Image muss separat ausgerollt werden; dieser Sprint rollt nichts aus.

Nachweis 012: [PR #33](https://github.com/niknight1403/VillaComputer/pull/33),
[Main-CI](https://github.com/niknight1403/VillaComputer/actions/runs/49358546756)
und [Live-Kompatibilitätsprüfung](https://github.com/niknight1403/VillaComputer/actions/runs/49358546750).
Railway war mit Schema 1.3 erreichbar; der laufende Build meldete noch keine Revision.

## 013 – Rechnerdiagnose mit Auftragsnummer und lesbarem Ergebnis

Der Android-Client übernimmt eine Auftragsnummer nur bei ausdrücklich
bestätigter Warteschlange. Die Oberfläche unterscheidet wartende, laufende
und abgeschlossene Diagnosen und zeigt geprüfte Messwerte eines
abgeschlossenen Auftrags statt Roh-JSON. Optionale Werte bleiben leer, wenn
der Worker sie nicht liefert. Messwerte sind ein Zeitstempel-Snapshot,
keine Live-Metrik. Die Integrationsprüfung verwendet ein isoliertes
PHP/SQLite-Backend, Einmalcodes und einen echten lokalen Python-Worker.

Nachweis 013: [PR #34](https://github.com/niknight1403/VillaComputer/pull/34),
[Main-CI](https://github.com/niknight1403/VillaComputer/actions/runs/49360061534).
Backend und Android grün; der Branch-Nachweis enthält 22 Android-Tests,
darunter vier Diagnose-Tests.

## 014 – Lokale Projektberichte ohne vorgetäuschte Live-Daten

Die mobile Web-App unterscheidet keinen Bericht, leer, unvollständig,
geladen und ungültig. Sie liest das tatsächliche VillaComputer-Format
einer Dateianalyse lokal im Tab, zeigt erkannte Build-Dateien und warnt
bei konkurrierenden npm-/pnpm-Lockdateien. Ein ungültiger neuer Import
ersetzt frühere Werte durch einen Fehlerstatus. Es gibt keine Übertragung,
Speicherung oder automatische GitHub-Verbindung.

Nachweis 014: [PR #35](https://github.com/niknight1403/VillaComputer/pull/35),
[Main-CI Android/Backend](https://github.com/niknight1403/VillaComputer/actions/runs/49361318283)
und [Mobile UI](https://github.com/niknight1403/VillaComputer/actions/runs/49361318089).
Der Produktions-Web-Build lief in fünf Browsergrößen ohne Datenübertragung beim Import.

## 015 – Debug-APK: Paketidentität, Signatur und Prüfsumme nachweisen

Die Android-CI prüft die tatsächliche APK gegen die Gradle-Ausgabe und
legt unabhängig vom APK-Download `debug-evidence.json` und `SHA256SUMS`
ab. Der Bericht enthält Paketname, Version, Build-Commit aus der CI und
den Fingerabdruck des geprüften öffentlichen Zertifikats. Der Commit
wird nicht als eingebettete oder kryptografische Herkunftsattestierung
der APK ausgegeben. Ein optionaler Vergleich mit einer zuvor separat
gehashten Debug-APK verlangt für die statische Update-Freigabe dieselbe
Paket-ID, dasselbe Zertifikat und einen höheren VersionCode. Das ersetzt
keinen tatsächlichen Android-Installationstest oder Produktionsschlüssel.

    python3 -B scripts/verify_debug_apk.py app-debug.apk --tools-dir <Android-Build-Tools> --expected-sha256 <SHA-256>

Optional zusätzlich `--previous-debug-apk`, `--previous-sha256` und
`--require-upgrade` verwenden. Der reine Nachweis veröffentlicht nichts.
Der im Sprint geprüfte Main-Debug-Build (5bd518b) war kein In-Place-Update
für die veröffentlichte Beta 4: Das Zertifikat war anders und der
VersionCode blieb bei 5. Beide APKs waren dennoch gültig debug-signiert.

Nachweis 015: [PR #36](https://github.com/niknight1403/VillaComputer/pull/36),
[Main-CI](https://github.com/niknight1403/VillaComputer/actions/runs/49363112643).
Debug-APK und Nachweis wurden separat heruntergeladen und erneut abgeglichen.
Die APK ist kein Produktions- oder direktes Beta-4-Update.

## 016 – Frische Testinstallation und Start ohne Netzwerk

Ein Standard-GitHub-Runner startet einen frischen Android-34-Emulator
(x86_64) und übernimmt nur die SHA-256-geprüfte Debug-APK desselben
CI-Laufs. Der Test schaltet Flugmodus ein, verifiziert, dass kein
Standardnetz aktiv ist, installiert ohne Überschreiben und gleicht die
installierte Datei bitgenau ab. Danach müssen das Dashboard im
Offline-Zustand und seine Einstellungen sichtbar sein. Ein erkannter
App-Absturz lässt die Prüfung fehlschlagen. Das ist keine Abnahme am
physischen Handy, kein Upgrade und kein Live-Login.

Nachweis 016: [PR #37](https://github.com/niknight1403/VillaComputer/pull/37),
[Main-CI](https://github.com/niknight1403/VillaComputer/actions/runs/49364733729).
Der separat heruntergeladene Android-Nachweis bestätigt SHA-256, Kaltstart
und sichtbares Offline-Dashboard am exakten Merge-Commit.

## 017 – Ungültige Adresse im Emulator abweisen

Der Geräte-Smoke-Test navigiert ohne Netz und ohne Anmeldung vom Dashboard
zu den Einstellungen. Er trägt eine ungültige HTTP-Adresse ein, prüft die
sichtbare Fehlermeldung und kontrolliert nach einem App-Neustart, dass die
vorherige HTTPS-Konfiguration erhalten blieb. XML und Screenshot belegen
den Zustand. Kein Produktivserver und kein physisches Gerät werden benutzt.

Nachweis 017: [PR #38](https://github.com/niknight1403/VillaComputer/pull/38),
[Main-CI](https://github.com/niknight1403/VillaComputer/actions/runs/49381987222).
Das separat gehashte Emulator-Artefakt belegt die sichtbare Ablehnung und
die unveränderte gespeicherte Adresse nach Neustart.

## 018 – Offline-Synchronisierung ohne Anmeldung prüfen

Der frische Emulator tippt in den Einstellungen auf „Jetzt synchronisieren“.
Ohne Anmeldung muss die App den Grund anzeigen und die lokale
Sync-Warteschlange leer lassen. Der Test bleibt im Flugmodus; er nimmt
keine Anmeldung vor und prüft keinen produktiven Sync-Lauf.

Nachweis 018: [PR #39](https://github.com/niknight1403/VillaComputer/pull/39),
[SDK-Reparatur #40](https://github.com/niknight1403/VillaComputer/pull/40),
[Main-CI](https://github.com/niknight1403/VillaComputer/actions/runs/49395678514).
Der separat gehashte Emulatorbeleg bestätigt fehlende Anmeldung und eine
leere Warteschlange.

## 019 – Lokale Warteschlange bei Wiederholung erhalten

Ein wiederholt eingereichter, identischer Auftrag behält seine Position,
seine bisherigen Versuche und den letzten Fehler. Dieselbe Auftrags-ID
mit anderem Inhalt wird nicht überschrieben. Der SQLite-Regressionscheck
schließt und öffnet die Datenbank neu und prüft, dass nur eine bestätigte
Auftrags-ID entfernt wird. Keine Serveranfrage und kein Live-Auftrag.

Nachweis 019: [PR #41](https://github.com/niknight1403/VillaComputer/pull/41),
[Main-CI](https://github.com/niknight1403/VillaComputer/actions/runs/49405707729).
SQLite- und Emulator-Artefakte wurden separat per SHA-256 abgeglichen.

## 020 – Nur bestätigte Aufträge entfernen

Eine Sync-Antwort kann nur die tatsächlich versandten und noch identischen
lokalen Zeilen bestätigen. Doppelte und fremde IDs erhöhen den Erfolg nicht;
fehlende Bestätigungen lassen Aufträge in der Warteschlange. Der lokale
SQLite-Test belegt auch den Schutz neu angelegter Zeilen gleicher ID.
Das Produktions-Backend wird nicht geändert oder für Mutationen aktiviert.

Nachweis 020: [PR #42](https://github.com/niknight1403/VillaComputer/pull/42),
[Main-CI](https://github.com/niknight1403/VillaComputer/actions/runs/49421555428).
XML und Emulatorbeleg getrennt per SHA-256 abgeglichen.

## 021 – Verspätete Synchronisierung nicht auf neue Sitzungen anwenden

Ein alter Sync-Aufruf kann nach einem Sitzungswechsel weder die neue
Anmeldung löschen noch Aufträge bestätigen oder als fehlgeschlagen markieren.
Coroutine-Abbruch wird weitergereicht und zählt nicht als Fehlversuch.
Bei Netzwerkfehlern werden nur noch identische Zeilen aus dem ursprünglichen
Batch markiert. Kein Produktivsync wird aktiviert.

Nachweis 021: [PR #43](https://github.com/niknight1403/VillaComputer/pull/43),
[Main-CI](https://github.com/niknight1403/VillaComputer/actions/runs/49433072590).
Zwei unabhängig SHA-256-geprüfte Artefakte belegen vier Sitzungsregressionen,
sieben SQLite- und Android-Checks sowie den Offline-Emulatorstart.

## 022 – Manuellen Sync nur einmal gleichzeitig starten

Offline-Leiste und Einstellungen verwenden denselben Sync-Aufruf. Während
ein manueller Aufruf läuft, startet ein zweiter weder einen weiteren
Batch noch einen späteren Wiederholungsversuch. Beide Startknöpfe zeigen
den laufenden Sync. Abbruch gibt die Sperre frei; der Zugang zur Warteschlange
und die bestehende Sitzungsprüfung bleiben unverändert.

Nachweis 022: [PR #44](https://github.com/niknight1403/VillaComputer/pull/44),
[Main-CI](https://github.com/niknight1403/VillaComputer/actions/runs/49464792632).
Coroutine-XML und Emulatorbeleg separat per SHA-256 abgeglichen.

## 023 – Dashboard-Cache bei Sitzungswechsel schützen

Eine verspätete Dashboard-Antwort darf den lokalen Cache nach einem Logout
oder einer Neuanmeldung nicht überschreiben. Abbruch wird weitergereicht.
Ein verspäteter Fehler meldet eine neue Sitzung nicht als offline.

Nachweis 023: [PR #45](https://github.com/niknight1403/VillaComputer/pull/45),
[Main-CI](https://github.com/niknight1403/VillaComputer/actions/runs/49481144058).
Android-XML und Emulatorbeleg unabhängig per SHA-256 abgeglichen.

## 024 – Dashboard-Anfragen derselben Sitzung zusammenhalten

Automatischer und manueller Abruf starten für dieselbe Sitzung nicht parallel.
Ein neuer Login kann sofort abrufen, ohne auf eine alte Antwort zu warten.
Das Ende einer alten Anfrage setzt weder den neuen Refresh-Zustand noch dessen
Sperre zurück. Beim Ausschalten der Abfrage wird der laufende Poll abgebrochen.

Nachweis 024: [PR #46](https://github.com/niknight1403/VillaComputer/pull/46),
[Main-CI](https://github.com/niknight1403/VillaComputer/actions/runs/49499523495).
Fünf Regressionstests und Offline-Emulator separat per SHA-256 abgeglichen.

## 025 – Einen abgebrochenen Verbindungstest wirklich stoppen

Ein abgebrochener Android-Verbindungstest beendet nun auch die laufende
HTTP-Anfrage, statt auf eine hängende Serverantwort zu warten. Die bisherige
HTTPS-, Redirect- und Größenprüfung bleibt erhalten. Lokale TLS-Regressionen
prüfen einen wartenden Request und einen erfolgreichen Request ohne
Anmeldedaten. Kein Produktionsserver wird kontaktiert.

Nachweis 025: [PR #47](https://github.com/niknight1403/VillaComputer/pull/47),
[Emulator-Korrektur #48](https://github.com/niknight1403/VillaComputer/pull/48),
[Main-CI](https://github.com/niknight1403/VillaComputer/actions/runs/49542070695).
Zwei unabhängig gehashte ZIPs bestätigen acht HTTP-Tests und den realen
Offline-Emulator einschließlich Ablehnung der HTTP-Adresse nach Eingabe.

## 026 – Anmeldung an Server und Sitzung binden

Eine verspätete Anmeldeantwort darf nicht als Sitzung eines anderen Servers
oder über einer inzwischen neu gespeicherten Sitzung landen. Während eine
Anmeldung läuft, startet die App keine zweite und übernimmt keinen
Serverwechsel. Tests verwenden synthetische Antworten statt eines Kontos.

Nachweis 026: [PR #49](https://github.com/niknight1403/VillaComputer/pull/49),
[Main-CI](https://github.com/niknight1403/VillaComputer/actions/runs/49565663512).
Zehn Android-Sitzungstests und frischer Offline-Emulator anhand zweier
unabhängig SHA-256-geprüfter ZIPs belegt; keine Live-Anmeldung.

## 027 – Abgebrochene und veraltete Aufträge nicht lokal übernehmen

Späte Antworten eines nicht mehr aktuellen Servers oder einer beendeten
Sitzung ändern weder den lokalen Stand noch die neue Anmeldung. Eine
abgebrochene Anfrage erzeugt keinen Offline-Auftrag. Tatsächliche
Netzwerkfehler der noch aktiven Sitzung nutzen weiter die Warteschlange.
Die Regressionstests verwenden synthetische Antworten.

Nachweis 027: [PR #50](https://github.com/niknight1403/VillaComputer/pull/50),
[Main-CI](https://github.com/niknight1403/VillaComputer/actions/runs/49592107282).
Dreizehn Sitzungstests und Offline-Emulator per unabhängigen SHA-256-Checks belegt.

## 028 – Abgebrochene Android-POSTs auch im Transport beenden

Beim Abbruch der Android-Coroutine wird der zugehörige OkHttp-Aufruf beendet.
Der Pfad verwendet bestehende HTTPS-, Header- und Antwortregeln. Lokale
TLS-Tests prüfen Abbruch und einen normalen POST. Eine bereits serverseitig
angenommene Änderung wird damit nicht rückgängig gemacht.

Nachweis 028: [PR #51](https://github.com/niknight1403/VillaComputer/pull/51),
[Main-CI](https://github.com/niknight1403/VillaComputer/actions/runs/49617600898).
Zehn HTTP-Tests mit lokalen TLS-Prüfungen sowie Android-Offline-Emulator per SHA-256 bestätigt.

## 029 – Abgebrochene Android-GETs nicht im Netz weiterlaufen lassen

Auch Dashboard- und Worker-GETs geben ihre HTTP-Verbindung bei Abbruch
frei. GET und POST teilen identische Antwort- und Fehlerregeln.
Lokale Tests prüfen laufende Verbindungen, erfolgreiche Antworten,
optionale Anmeldedaten im Header und redigierte HTTP-Fehler.

Nachweis 029: [PR #52](https://github.com/niknight1403/VillaComputer/pull/52),
[Main-CI](https://github.com/niknight1403/VillaComputer/actions/runs/49642095687).
Zwölf HTTP-Tests und laufender Offline-Emulator per unabhängigen SHA-256-Checks belegt.

## 030 – Erklären, warum eine Rechnerdiagnose warten kann

Die Android-Anzeige unterscheidet fehlende Berechtigung, veraltete
Meldungen, pausierte oder nicht bestätigte Auftragsannahme von einem
aktuell gemeldeten bereitstehenden Rechner. Eine Meldung bedeutet noch
nicht, dass ein Auftrag übernommen wurde. Das manuelle Einreihen bleibt
bewusst möglich; es wird kein Live-Auftrag für diese Prüfung ausgelöst.

Nachweis 030: [PR #53](https://github.com/niknight1403/VillaComputer/pull/53),
[Main-CI](https://github.com/niknight1403/VillaComputer/actions/runs/49665535158)
mit sieben verifizierten Status-/Layouttests und erfolgreichem Offline-Emulator im zweiten Versuch.

## 031 – Bestätigte Diagnosewerte bei Verbindungsverlust lesbar halten

Ein verlorener oder vorübergehend nicht erreichbarer Worker-Status lässt
bestätigte Messwerte derselben Sitzung lesbar, ohne Zeitstempel neu zu setzen.
Die Ansicht ist als nicht aktuell gekennzeichnet und bietet keine Steuerung.
Zugriffsfehler, ungültige Antworten und ein Sitzungswechsel lassen alte Werte
nicht weiter anzeigen. Der Test verwendet nur synthetische Daten.

Nachweis 031: [PR #54](https://github.com/niknight1403/VillaComputer/pull/54),
[Main-CI](https://github.com/niknight1403/VillaComputer/actions/runs/49694696233)
mit zehn unabhängig verifizierten Testfällen und erfolgreichem Offline-Emulator.

## 032 – Worker-Steuerung erst nach erneuter Statusbestätigung

Wenn das Dashboard wieder erreichbar ist, gilt ein alter Worker-Status
nicht als aktuell. Bestätigte Messwerte bleiben lesbar, aber Einladungen,
Auftragsannahme und Diagnose starten erst nach einer gültigen neuen
Statusantwort. Offene Zugriffs-Dialoge werden beim Verbindungswechsel
geschlossen. Es wird keine Live-Aktion getestet.

Nachweis 032: [PR #55](https://github.com/niknight1403/VillaComputer/pull/55),
[Main-CI](https://github.com/niknight1403/VillaComputer/actions/runs/49711865769)
mit elf unabhängig verifizierten Testfällen und echtem Offline-Emulator.

## 033 – Wiederherstellung nur aus vollständiger SQLite-Sicherung

Die Probe-Wiederherstellung lehnt eine aktive WAL-Datenbank sowie eine
isolierte Kopie ihrer Hauptdatei ab, selbst mit passender Prüfsumme und
intaktem SQLite-Dateiformat. Nicht in die Hauptdatei geschriebene
Transaktionen könnten sonst fehlen. Ein Ziel mit vorhandener SQLite-
Begleitdatei wird ohne Änderung abgewiesen. Die reguläre Sicherung über
die SQLite-Backup-API darf weiterhin aus einer WAL-Datenbank lesen;
alle Prüfungen laufen ausschließlich mit Wegwerf-Daten.

Nachweis 033: [PR #56](https://github.com/niknight1403/VillaComputer/pull/56),
[Main-CI](https://github.com/niknight1403/VillaComputer/actions/runs/49728281270)
mit beiden SQLite-Regressionen, Android-Prüfung und echtem Offline-Emulator.

## 034 – Alte App-Sitzungen in einer Probewiederherstellung verwerfen

Die optionale Flagge `--expire-app-sessions` arbeitet nur auf einer neuen
Kopie nach Prüfsummen- und Integritätsprüfung. Alte App-Anmeldungen gelten
dort nicht mehr; Benutzer und Audit-Berichte bleiben erhalten. Die
ursprüngliche Sicherung und die laufende Datenbank ändern sich nicht.
Ohne die Flagge bleibt die Wiederherstellung bytegleich. Die neue
Prüfsumme der veränderten Kopie wird separat ausgegeben.

Nachweis 034: [PR #57](https://github.com/niknight1403/VillaComputer/pull/57),
[Main-CI](https://github.com/niknight1403/VillaComputer/actions/runs/49745799712).
Drei SQLite-Regressionen, synthetische PHP-Anmeldung auf der Wiederherstellung,
Android-Prüfung und echter Offline-Emulator bestanden.

## 035 – SQLite-Sicherung erst nach bestätigtem Verzeichnissync melden

Der Inhalt wird weiterhin vor Veröffentlichung synchronisiert. Anschließend
wird auch das Zielverzeichnis nach dem Anlegen des finalen Namens und Entfernen
der temporären Datei synchronisiert. Wenn das nicht gelingt, meldet das
Werkzeug keinen Erfolg und lässt die bereits angelegte Kopie zur Prüfung
stehen. Vor erneutem Versuch den Zustand prüfen und einen neuen Pfad wählen.
Es wird keine vorhandene Kopie überschrieben.

Nachweis 035: [PR #58](https://github.com/niknight1403/VillaComputer/pull/58),
[Main-CI](https://github.com/niknight1403/VillaComputer/actions/runs/49766249669).
Beide SQLite-Regressionen, Android-Prüfung und echter Offline-Emulator bestanden.

## 036 – Inhalt des Backend-Pakets mit dem Git-Stand abgleichen

Die ZIP-Prüfsumme belegt die übertragenen Bytes. Mit `--repo` vergleicht
die Prüfung zusätzlich jede Website-Datei mit dem ausgewählten Commit in
einer vertrauenswürdigen lokalen Git-Kopie. Ein bearbeiteter Arbeitsbaum
beeinflusst das Ergebnis nicht. Die CI verlangt den Git-Abgleich; ohne
`--repo` wird nur die Commit-Angabe im Manifest geprüft.

Nachweis 036: [PR #59](https://github.com/niknight1403/VillaComputer/pull/59),
[Main-CI](https://github.com/niknight1403/VillaComputer/actions/runs/49787991821).
Byteabgleich für alle 15 Paketdateien, Android-Prüfung und Offline-Emulator bestanden.

## 037 – Portablen Worker aus dem geprüften Commit bauen

Der CI-Build verpackt die vier vorhandenen Worker-Module aus dem exakten
Git-Commit, nicht aus dem bearbeitbaren Arbeitsbaum. Fehlende Module oder
symbolische Links werden abgewiesen. Das vollständige Paket erscheint erst
nach erfolgreichem Build am Ziel, ohne vorhandene Dateien zu überschreiben.
Der bisherige lokale Aufruf bleibt möglich, bindet das Paket aber nicht an Git.

Nachweis 037: [PR #61](https://github.com/niknight1403/VillaComputer/pull/61),
[Main-CI](https://github.com/niknight1403/VillaComputer/actions/runs/49810386362).
Revisionsgebundener Worker, isolierte echte Audit-Ausführung und Offline-Emulator bestanden.

## 038 – Worker-Paket prüfen, bevor es gestartet wird

Die Prüfung vergleicht Prüfsumme und ZIP-Bytes mit dem exakten Commit aus
einer vertrauenswürdigen Git-Kopie. Ein Paket aus einem anderen Commit
wird auch mit seiner eigenen korrekten Prüfsumme abgelehnt. Das vorgelegte
Paket wird dabei weder entpackt noch ausgeführt. Die CI prüft vor dem
synthetischen Worker-Test; der Prüfer ist auch für Downloads nutzbar.

Nachweis 038: [PR #62](https://github.com/niknight1403/VillaComputer/pull/62),
[Main-CI](https://github.com/niknight1403/VillaComputer/actions/runs/49835682362).
Getrennte Prüfsummen für Test- und API34-Offline-Emulatorarchive bestätigt.

## 039 – Letzte Rechnermeldung mit der Serverzeit anzeigen

Meldealter, Auslastung und Diagnose-Verfügbarkeit verwenden dieselbe Zeitbasis.
Ein Wert nach dem Zeitpunkt der letzten Serverantwort bleibt unbestätigt, bis
eine neue Antwort ihn bestätigt. Die UI verspricht ab einer Minute keine
sekundengenaue Aktualität.

Nachweis 039: [PR #63](https://github.com/niknight1403/VillaComputer/pull/63),
[Main-CI](https://github.com/niknight1403/VillaComputer/actions/runs/49874586404).
Neue Zeitgrenzen im separat geprüften WorkerStatus-Testbericht bestätigt.

## 040 – Unbestätigte Diagnoseaufträge eindeutig anzeigen

Bei einem Abbruch oder einer unlesbaren Antwort ist nicht bekannt, ob
der Auftrag eingereiht wurde. Android verweist dann auf die Auftragsliste,
statt einen Serverfehlertext anzuzeigen oder erneut zu senden. Nur eine
bestätigte positive Auftrags-ID wird als wartende Diagnose angezeigt.

Nachweis 040: [PR #64](https://github.com/niknight1403/VillaComputer/pull/64),
[Main-CI](https://github.com/niknight1403/VillaComputer/actions/runs/49899900664).
Auftragsquittung und Fehlerhinweis im separat geprüften Android-Testbericht bestätigt.

## 041 – Diagnoseende ohne bestätigtes Ergebnis unterscheiden

Der Serverstatus «completed» bestätigt das Ende der Verarbeitung. Android
zeigt «Abgeschlossen» nur, wenn auch die Messwerte gültig sind. Fehlende
oder unlesbare Daten werden als nicht bestätigtes Ergebnis angezeigt;
unverarbeitete Serverdaten bleiben ausgeblendet.

Nachweis 041: [PR #65](https://github.com/niknight1403/VillaComputer/pull/65),
[Main-CI](https://github.com/niknight1403/VillaComputer/actions/runs/49923529249).
Android-, Backend- und API34-Offline-Emulatorprüfung bestanden; beide Nachweisarchive separat geprüft.

## 042 – Runner-Übersicht ohne sichtbare Zugangsdaten

Die Android-Runnerliste zeigt Namen und Status, aber keine vom Server
zurückgegebenen Runner-Token. Die Übersicht und ihre TalkBack-Inhalte
enthalten diese Zugangsdaten nicht. Registrierung und Heartbeat bleiben
unverändert.

Nachweis 042: [PR #66](https://github.com/niknight1403/VillaComputer/pull/66),
[Main-CI](https://github.com/niknight1403/VillaComputer/actions/runs/49943415707).
Android, Backend und Offline-Emulator bestanden; Test- und Emulatorarchive separat geprüft.

## 043 – Aktionen für verschwundene Aufträge entfernen

Eine geöffnete Auftragsansicht zeigt die Daten aus der aktuellen Liste, nicht
eine gespeicherte Kopie des Auftrags. Wenn die ID in der Liste fehlt, zeigt
Android einen Hinweis und blendet sämtliche Auftrags- und Checkpoint-Aktionen aus.

Nachweis 043: [PR #67](https://github.com/niknight1403/VillaComputer/pull/67),
[Main-CI](https://github.com/niknight1403/VillaComputer/actions/runs/49961171491).
Android, Backend und Offline-Emulator bestanden; Test- und Emulatorarchive separat geprüft.

## 044 – Neuesten Log-Eintrag auch bei voller Historie anzeigen

Der Android-Live-Modus reagiert auf einen neuen letzten Eintrag, auch wenn
der Server nur die letzten N Einträge zurückgibt und die Liste gleich lang
bleibt. Bei abgeschaltetem Live-Modus wird die Leseposition nicht durch
diese Aktualisierung übersprungen.

Nachweis 044: [PR #68](https://github.com/niknight1403/VillaComputer/pull/68),
[Main-CI](https://github.com/niknight1403/VillaComputer/actions/runs/49977454998).
Android, Backend und Offline-Emulator bestanden; Test- und Emulatorarchive separat geprüft.

## 045 – Dateianalyse nach ungültigem Zwischenstand korrekt neu zählen

Die Wiederaufnahme bindet den Index und die Zwischenzahlen an einen Hash der
sortierten obersten Einträge (Name, Art, Dateigröße) im gewählten Ordner.
Ändert sich diese Übersicht oder ist der Zwischenstand unplausibel, wird neu
gezählt. Neue Zwischenstände behalten fortlaufende Sequenznummern. Der Hash
bestätigt keine unveränderten Inhalte tieferer Unterordner.

Nachweis 045: [PR #69](https://github.com/niknight1403/VillaComputer/pull/69),
[Main-CI](https://github.com/niknight1403/VillaComputer/actions/runs/49993914476).
53 Worker-Tests, Paketabgleich und Audit bestanden; Android- und Emulatorbelege separat geprüft.

## 046 – Diagnoseergebnis bei kurzer Verbindungsstörung erneut zustellen

Nur das bereits ermittelte Ergebnis kann nach einem vorübergehenden
Transport- oder Gatewayfehler einmal unverändert erneut gesendet werden.
Es wird kein zweiter Auftrag angenommen und keine neue Messung ausgelöst.
Serverseitige Ablehnungen bleiben Fehler und werden nicht erneut gesendet.

Nachweis 046: [PR #70](https://github.com/niknight1403/VillaComputer/pull/70),
[Main-CI](https://github.com/niknight1403/VillaComputer/actions/runs/50012359259).
55 Worker-Tests, Paketabgleich und Audit bestanden; Android- und Emulatorbelege separat geprüft.

## 047 – Private Gerätepfade aus Fehlerberichten fernhalten

Dateianalysen und Optimierungsprüfungen melden bei einem Betriebssystemfehler
nur einen standardisierten Fehlercode. Lokale absolute Pfade und freie
Fehlertexte werden nicht zum Server gesendet. Die Einstufung für spätere
Wiederholungen bleibt unverändert.

Nachweis 047: [PR #71](https://github.com/niknight1403/VillaComputer/pull/71),
[Main-CI](https://github.com/niknight1403/VillaComputer/actions/runs/50033745180).
56 Worker-Tests, Paketabgleich und Audit bestanden; Android- und Emulatorbelege separat geprüft.

## 048 – Unvollständige Dateiübersicht ehrlich kennzeichnen

Wenn Einträge während der Bestandsaufnahme nicht gemessen werden können,
wird das Ergebnis als unvollständig markiert. Nicht gemessene Dateien
werden weder als Dateien noch als Bytes gezählt. Der Zwischenstand bewahrt
die Markierung; Fehlermeldungen enthalten keine lokalen Dateipfade.

Nachweis 048: [PR #72](https://github.com/niknight1403/VillaComputer/pull/72),
[Main-CI](https://github.com/niknight1403/VillaComputer/actions/runs/50054981179).
58 Worker-Tests, Paketabgleich und Audit bestanden; Android- und Emulatorbelege separat geprüft.

## 049 – Dateianalyse auch bei großen Wurzelordnern begrenzen

Das bestehende Eintragslimit gilt auch für die Wurzelebene und wird
zwischen Unterordnern und späteren Nachbareinträgen geteilt. Ein begrenzter
Bestand wird als unvollständig markiert. Zu große alte Zwischenstände werden
nicht als gültiger Zählbeginn übernommen.

Nachweis 049: [PR #73](https://github.com/niknight1403/VillaComputer/pull/73),
[Main-CI](https://github.com/niknight1403/VillaComputer/actions/runs/50078745844).
60 Worker-Tests, Paketabgleich und Audit bestanden; Android- und Emulatorbelege separat geprüft.

## 050 – Auch übersprungene Einträge bei Unterordnern begrenzen

Unterordner teilen pro Prüfversuch ein Inspektionsbudget. Symbolische Links
und nicht klassifizierte Einträge verbrauchen Budget, werden aber weiterhin
nicht gezählt oder verfolgt. Eine Überschreitung markiert das Ergebnis und
den Zwischenstand als unvollständig.

Nachweis 050: [PR #74](https://github.com/niknight1403/VillaComputer/pull/74),
[Main-CI](https://github.com/niknight1403/VillaComputer/actions/runs/50103753165).
61 Worker-Tests, Paketabgleich und Audit bestanden; Android- und Emulatorbelege separat geprüft.

## 051 – Fehlerhafte Auftragsantwort nicht mit Leerlauf verwechseln

Die Auftragsabfrage erfordert das Feld `job`. Ein explizites `null`
heißt weiterhin, dass kein Auftrag bereitsteht. Fehlt das Feld, meldet
der Worker einen Protokollfehler und sendet weder Folgeereignisse noch
einen Zwischenstand.

Nachweis 051: [PR #75](https://github.com/niknight1403/VillaComputer/pull/75),
[Main-CI](https://github.com/niknight1403/VillaComputer/actions/runs/50128712911).
63 Worker-Tests, Paketabgleich und Audit bestanden; Android- und Emulatorbelege separat geprüft.

## 052 – Defekte Serverantworten eindeutig melden

Nicht lesbare JSON-Antworten werden als Protokollfehler gemeldet, ohne
den Antwortinhalt auszugeben. Bei der Registrierung wird die reservierte
Schlüsseldatei entfernt. Fehlerhafte Antworten lösen weder neue
Aufträge noch automatische Wiederholungen desselben Requests aus.

Nachweis 052: [PR #76](https://github.com/niknight1403/VillaComputer/pull/76),
[Main-CI](https://github.com/niknight1403/VillaComputer/actions/runs/50152517648).
65 Worker-Tests, Paketabgleich und Audit bestanden; Android- und Emulatorbelege separat geprüft.

## 053 – Abgebrochene HTTP-Antworten nicht als Erfolg werten

Bricht eine Antwort vor der angekündigten Länge ab, gilt sie auch bei
scheinbar vollständigem JSON als unvollständig. Der Worker verwirft den
Antwortinhalt. Das gilt bei der Registrierung und der Auftragsabfrage.
Die bereits begrenzte Wiederholung für den Versand identischer Ergebnisse bleibt bestehen.

Nachweis 053: [PR #77](https://github.com/niknight1403/VillaComputer/pull/77),
[Main-CI](https://github.com/niknight1403/VillaComputer/actions/runs/50175117020).
67 Worker-Tests, Paketabgleich und Audit bestanden; Android- und Emulatorbelege separat geprüft.

## 054 – Unzuverlässige CPU-Messwerte nicht als Prozentwert melden

Wenn ein verwendeter Linux-CPU-Zähler zwischen den Stichproben sinkt
oder die Anzahl der verwendeten Zähler wechselt, entfällt der CPU-Wert.
Eine gültige RAM-Messung wird weiterhin separat gemeldet.

Nachweis 054: [PR #78](https://github.com/niknight1403/VillaComputer/pull/78),
[Main-CI](https://github.com/niknight1403/VillaComputer/actions/runs/50194369772).
69 Worker-Tests, Paketabgleich und Audit bestanden; Android- und Emulatorbelege separat geprüft.

## 055 – Konflikte zwischen Node-Paketmanagern sichtbar machen

Die Projektanalyse erkennt npm (auch Shrinkwrap), pnpm, Yarn und Bun anhand
fester Dateinamen. Zwei Formate desselben Paketmanagers zählen nur einmal.
Der lokale Web-Import zeigt die neuen Namen an und warnt erst, wenn mehrere
Paketmanager erkannt wurden. Dateiinhalte werden für die Erkennung nicht gelesen.

Nachweis 055: [PR #79](https://github.com/niknight1403/VillaComputer/pull/79),
[Main-CI](https://github.com/niknight1403/VillaComputer/actions/runs/50218817364),
[Main-Web-CI](https://github.com/niknight1403/VillaComputer/actions/runs/50218817333).
71 Worker-Tests, fünf Chromium-Größen, Android und Offline-Emulator bestanden.

## 056 – Keine Ressourcenwarnung durch Rundung erzeugen

Der schreibgeschützte Worker-Audit rundet RAM- und Speicherwerte normalerweise
auf zwei Stellen. Direkt oberhalb von 10 Prozent bleibt die zusätzliche
Genauigkeit erhalten, damit ein Wert nicht fälschlich als Warnung gilt.
Genau 10 Prozent lösen weiterhin eine Warnung aus. Es werden keine Änderungen
automatisch ausgeführt.

Nachweis 056: [PR #80](https://github.com/niknight1403/VillaComputer/pull/80),
[Main-CI](https://github.com/niknight1403/VillaComputer/actions/runs/50241783530).
Beide Grenzwerttests, 101 Worker-Tests, Paketabgleich und Audit bestanden.
Android- und Emulatorbelege wurden unabhängig geprüft.

## 057 – RAM-Druck im Heartbeat-Bericht exakt unterscheiden

Die Administratoransicht entscheidet anhand der gemeldeten MiB, nicht anhand
des gerundeten Prozentwerts. Bei Werten knapp über 10 Prozent bleibt die
zusätzliche Anzeigegenauigkeit erhalten. Genau 10 Prozent melden weiterhin
Druck. CPU-Druck und fehlende oder veraltete Messwerte bleiben davon getrennt.
Diese Änderung startet oder verändert keine Aufträge.

Kein Nachweis aus GitHub ersetzt einen Live-Rollout, ein Backup der Live-Datenbank
oder eine signierte Produktions-APK.
