# VillaComputer 1.0.1 Beta 3

Die Android-Testversion (Versionscode 4) läuft unter com.villacomputer.app.debug
getrennt von der bisherigen App. Sie übernimmt keine Konten oder Serverdaten.
Bei einer älteren Debug-Installation mit abweichender Signatur kann Android
ein direktes Update ablehnen. Nur für Testdaten verwenden.

1. APK und SHA256SUMS herunterladen und die Prüfsumme abgleichen.
2. Unter Einstellungen den eigenen HTTPS-Server ohne Pfad eintragen.
3. Verbindung prüfen. Bei einem Fehler die Serveradresse korrigieren.
   Für einen Serverwechsel zuerst abmelden.
4. Bei bestätigtem Schema ab 1.3 separat Anmeldung und Worker testen.

Die Beta prüft auch gespeicherte Adressen bei jeder API-Anfrage.
Ein Transportfehler erscheint in der Serverdiagnose einmal pro Route.
Das PHP-Archiv ist für eine separate Testinstallation bestimmt.
Die Produktionskriterien in RELEASE_GATE.json bleiben offen.

## Portabler Worker

Das Release enthält VillaComputer-worker.pyz für Python ab 3.10.
Die Datei benötigt keine zusätzlichen Python-Pakete. Im Downloadordner
mit allen drei Dateien und SHA256SUMS zuerst die Integrität prüfen.

```sh
sha256sum -c SHA256SUMS
python3 -I VillaComputer-worker.pyz --help
```

Für die Registrierung gemäß README VC_BASE_URL, VC_WORKER_ID und
VC_KEY_FILE setzen. Dann mit einem frischen Einmalcode anmelden.

```sh
python3 -I VillaComputer-worker.pyz --enroll
python3 -I VillaComputer-worker.pyz --once
```

Bei HTTP 503 ist der Server aktuell nicht verfügbar. Für die Beta einen
eigenen HTTPS-Testserver verwenden. Keine produktiven Zugangsdaten eingeben.
