# VillaComputer 1.0.1 Beta 1

Die Android-Testversion (Versionscode 2) läuft unter com.villacomputer.app.debug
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
