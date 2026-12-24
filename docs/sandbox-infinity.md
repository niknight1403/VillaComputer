# Infinity: isolierte lokale Prüfaufträge (erster, begrenzter Ausbau)

`worker/sandbox_runner.py` stellt eine tatsächliche, aber strikt begrenzte
Linux-Ausführungsschicht für feste Offline-Python-Prüfprofile bereit. Kein
beliebiger Shell-/Terminal-Auftrag, kein Host-Fallback, keine automatische
Installation, kein Netzwerkzugriff und keine Weitergabe von Rohlogs.

## Betrieb und Schnittstelle

Der Betreiber muss einen **unprivilegierten Linux-Worker**, eine ausdrücklich
autorisierte Projektwurzel (`VC_WORKSPACE`), systemweit installierte und für
seinen Worker nicht beschreibbare `/usr/bin/bwrap`, `/usr/bin/prlimit` und
`/usr/bin/python3` sowie funktionierende User-/PID-/Netz-Namespaces bereitstellen.
Die Sandbox bleibt standardmäßig gesperrt: erst `VC_SANDBOX_ENABLE=1` erlaubt
versuchte Ausführung. Ein Job kann weder diese Einstellung noch die Toolchain,
Timeouts, Shellbefehle, Env-Variablen oder Berechtigungen verändern.

```python
from sandbox_runner import run_profile
result = run_profile('python-unittest', project='authorized-repo')
```

Dieser lokale Aufruf ist für den Worker bestimmt. Der Job-Adapter darf nur
`profile` und den relativen Verzeichnispfad `project` übernehmen, muss die
existierende Admin-/Projektberechtigung und den Worker-Lease beibehalten und
`status != 'OK'` als nicht bestanden behandeln. Weil Snapshot, Preflight und
eigentlicher Lauf zusammen dauern können, empfiehlt sich ein ausreichender,
begrenzter Lease von mindestens 120 Sekunden; ein abgelaufener Lease darf keine
Abnahme erzeugen. Das Modul setzt keine Projektberechtigung selbst und erlaubt
keinen Zugriff auf weitere Rechner.

| Profil | Was tatsächlich ausgeführt wird | Was es nicht beweist |
| --- | --- | --- |
| `python-unittest` | Standardbibliothek `unittest`-Tests unter `tests/`, mindestens ein ausgeführter Test erforderlich | Externe Abhängigkeiten, Pytest, echte E2E-Abnahme |
| `python-syntax` | Python-Quellen mit `compile` prüfen, mindestens eine Datei erforderlich | Funktionalität, Paketbuild |

Statuswerte: `OK`, `FAILED`, `TIMEOUT`, `OUTPUT_LIMIT`, `SANDBOX_UNAVAILABLE`,
`BLOCKED_OPT_IN`, `INVALID_PROFILE`, `OUTSIDE_WORKSPACE`, `NOT_A_DIRECTORY`,
`INPUT_LIMIT`. Ergebnisdaten enthalten feste Status-/Profilfelder, Dauer,
und bei tatsächlich gestarteter isolierter Prüfung Exit-Code, Byteanzahl und
SHA-256 des bis zur Grenze empfangenen kombinierten Outputs (keine Rohlogs),
Snapshot-Dateianzahl und -Byteanzahl sowie `isolation_preflight: PASS`.
`OK` bezeichnet einen beobachteten Exit 0 der geprüften Kommandozeile, nicht
verifizierte Korrektheit beliebiger Tests aus fremdem Quellcode.

## Sicherheitsgrenzen

- Kein Projektpfad außerhalb der zugelassenen Wurzel; Verzeichniskomponenten
  werden FD-relativ und ohne Symlink-Folgen geöffnet. Snapshot-Lesezugriffe
  sind begrenzt; Hardlinks, geänderte Dateien während des Lesens und
  übergroße Projekte werden abgewiesen. Keine Symlinks oder Spezialdateien
  im Snapshot. Versteckte Dateien, typische Schlüsseldateien und bekannte
  Abhängigkeits-/Buildverzeichnisse werden nicht kopiert. Das ersetzt keine
  Prüfung auf Secrets im Quellcode und ist **kein** vollständiges Projektbackup.
- Temporäres Verzeichnis mit privaten Rechten, anschließend Lesemount unter
  `/project`. System-Python und Systembibliotheken werden nur lesend
  eingebunden; keine Host-Home-/etc-Konfiguration und keine Host-Root-Mounts.
  `/tmp` ist begrenzt auf 16 MiB. Root, Proc und Dev werden im Mount-Namespace
  lesend remontiert. Kein Netz-Namespace-Share, kein Credential-Env, kein
  beliebiges Einbinden von Verzeichnissen. Keine permanenten Artefakte derzeit.
- Rootless Bubblewrap mit `--unshare-all`, `--disable-userns`, `--cap-drop ALL`,
  separatem PID-Namespace und Parent-Death-Signal. Der Kernel muss alle
  notwendigen Sicherheitsfunktionen unterstützen. Ergänzender Seccomp-Filter
  für x86_64/aarch64 sperrt Prozess-/Thread-Erzeugung, Socket-Erzeugung,
  Namespace-Wechsel und io_uring. Keine Umgehung durch Hostausführung.
  Kontrollierter Einzelprozess statt uneingeschränkter Builds, 512 MiB
  Adressraum, 30 Sekunden CPU, 40 Sekunden Wall-Clock, 64 Dateideskriptoren,
  8 MiB Einzeldateilimit, 256 KiB Ausgabebudget. Bei Timeout oder Output-Limit
  wird der Launcher beendet; der PID-Namespace/Parent-Death beendet die
  isolierte Laufzeit. 5.000 Snapshot-Einträge, 20 Ebenen, 32 MiB Gesamtquellen,
  2 MiB Einzelfile. Kein cgroup-Manager und keine aggregierte Host-Ressourcen-
  abnahme für mehrere parallele Jobs; die Worker-Zuteilung bleibt maßgeblich.
- Vor **jeder** isolierten Ausführung prüft derselbe Sandbox-Aufbau mit festem
  Preflight-Code, ob Socket/Fork gesperrt, Umgebung begrenzt, `/project` und
  Root nicht beschreibbar und `/tmp` beschreibbar sind. Wenn die Probe nicht
  exakt erfolgreich ist, wird keine Repository-Codeausführung gestartet.

Grenzen: keine allgemeine Sandboxing-Zertifizierung gegen Kernel-Exploits,
keine Freigabe beliebiger unbekannter Programme. Die Systembibliotheken und
Toolchain müssen vertrauenswürdig und gepatcht bleiben. Ein Testprogramm kann
unrichtige Prüfergebnisse ausgeben; unabhängige Tests bleiben Pflicht.

## Verifikation und offene Abnahme

`python3 -B -m unittest discover -s worker -p test_sandbox_runner.py -v`

13 Tests decken unter anderem Opt-in, Pfad-/Snapshot-Policy, Größen- und
Output-Grenzen, Timeout, Preflight-Refusal und tatsächliche Startprobe ab.
Auf dem Entwicklungsrechner war `/usr/bin/bwrap` zwar vorhanden, ein echter
rootless Preflight scheiterte aber bereits beim Namespace-Aufbau mit
`loopback: Failed to create NETLINK_ROUTE socket: Operation not permitted`.
Der mit aktiviertem Opt-in tatsächlich aufgerufene Runner lieferte daher
`SANDBOX_UNAVAILABLE`; keine Repository-Codeausführung. **Offline-
Unit-Test/Policy-Verifikation ist nicht native Sandbox-Abnahme.**

Eine geeignete autorisierte Linux-Ausführungsumgebung muss noch einen realen
Python-Testlauf inklusive absichtlich fehlgeschlagenem und leerem Test sowie
Netz-/Datei-/Prozess-Isolation nachweisen. Bis dahin bleibt native Ausführung
`BLOCKED`, nicht grün. Allgemeine Builds, PHP/Node/Rust/Go/Android-Profile,
vertrauenswürdig gepinnte Dependency-Installation, schreibbare Projektkopien,
Artefaktübernahme und Live-Build-Logs sind nicht Teil dieses Inkrements.

The first dedicated native CI attempt on standard Ubuntu 24.04 (run 51477774542) returned SANDBOX_UNAVAILABLE after successful distribution-package installation. The cloud worker separately reported an isolation permission denial. The unchanged mandatory real test is also attempted on the currently supported standard Ubuntu 26.04 VM, which includes the restricted distribution Bubblewrap AppArmor profile. No security setting or namespace restriction is disabled. Preflight diagnostics now classify fixed operator probe failures into bounded reason codes rather than exposing raw output. Native acceptance must still actually pass.

The Ubuntu 26.04 run 51478010327 reached an invariant failure with Bubblewrap 0.11.1. Upstream v0.11.1 explicitly sets `PWD` to the new cwd after `--clearenv` (see [upstream source](https://raw.githubusercontent.com/containers/bubblewrap/v0.11.1/bubblewrap.c)). The preflight now accepts only `PWD=/project` and independently confirms the actual cwd; all other environment keys remain denied. Specific safe diagnostic codes distinguish root/home/shadow/environment, socket/fork, project/root writability and scratch failures. The same positive and negative controls are still mandatory.
