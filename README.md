# VillaComputer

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
python3 -B -m unittest discover -s worker
python3 tests/compute.py
```

Der zweite Befehl startet einen temporären PHP-Server auf der Loopback-Adresse
und führt zwei Diagnosen mit eigener SQLite-Datenbank aus. Dabei prüft er
Anmeldung, Sitzungssperre nach Logout, Ablehnung nicht erlaubter Aufträge
und die Übernahme eines abgelaufenen Auftrags. Die Datenbank wird danach gelöscht.

### Eigener Betrieb

1. Vor dem Update bestehende Daten sichern. PHP-FPM und Nginx müssen denselben
   Pfad /site für villacomputer/backend/site verwenden. Die Vorlage erwartet
   PHP-FPM auf 127.0.0.1:9000 und einen vorgeschalteten HTTPS-Endpunkt.
   Den Datenordner nur für den PHP-Prozess beschreibbar machen.
2. Zwei getrennte Zufallswerte mit jeweils 32 Zufallsbytes als Hex erzeugen.
   VC_WORKER_KEY im PHP-FPM-Pool und auf vertrauenswürdigen Workern hinterlegen.
   VC_ADMIN_BOOTSTRAP_TOKEN nur für die Ersteinrichtung an PHP-FPM übergeben.
   Keine Schlüssel in App, Git oder Logs speichern.
3. Bei leerer Nutzerverwaltung einmalig POST /api/v1/auth/bootstrap mit
   dem Header X-VC-Bootstrap-Token und einem JSON-Objekt mit username und
   password (mindestens 12 Zeichen) senden. Anschließend den Bootstrap-Wert
   entfernen und PHP-FPM neu laden. Bestehende Konten vorher separat prüfen.
4. Auf dem Rechner VC_BASE_URL als HTTPS-Ursprung ohne Pfad und VC_WORKER_ID
   als eindeutigen Namen setzen. Mit python3 worker/worker.py starten.
   Alle Rechner mit gemeinsamem Schlüssel gehören zur selben Vertrauensgruppe.
   Bei Verlust den Schlüssel auf Server und allen Workern wechseln.
5. In Android dieselbe Serveradresse wählen, als Admin anmelden, Diagnose
   anfordern und das Dashboard aktualisieren. Ohne laufenden Worker bleiben
   Aufträge in der Warteschlange.

Der allgemeine Synchronisationsdienst, KI-Inferenz und die Steuerung beliebiger
Prozesse bleiben deaktiviert. Ein grüner Testlauf bestätigt keine Live-Bereitstellung.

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
