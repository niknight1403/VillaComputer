# OmniMesh: erste lokale Routing-Stufe

Status: implementierter lokaler Adapter, Transport-/Fehler-/Parallelitätstests
gegen echte HTTP-Loopback-Testserver. **Kein Nachweis einer laufenden KI.**
Dieser Baustein allein installiert weder Ollama noch Modelle und stellt keine
Verbindung zu Experiential, LiteLLM, GPU-Farmen, MCP oder Cloud-Endpunkten her.
Der bestehende explizite Experiential-Adapter bleibt davon getrennt. Es gibt
keinen automatischen Wechsel auf ihn, keine API-Keys und keine bezahlte Route.

## Voraussetzungen (nur durch einen autorisierten Worker-Betreiber)

- Einen vertrauenswürdigen, bereits eingerichteten Ollama-Dienst mit festem
  lokalem Modell betreiben. Cloud-Modus am **Ollama-Server** abschalten (siehe
  [offizielle Ollama FAQ](https://docs.ollama.com/faq), `OLLAMA_NO_CLOUD=1`),
  Anbieter-Credentials nicht bereitstellen und ausgehenden Netzwerkverkehr
  des Ollama-Dienstes einschränken. `VC_MESH_LOCAL_ONLY=1` ist das explizite
  Betreiber-Attest dieser Voraussetzungen, kein Beweis einer Netzwerksandbox.
- Vom Betreiber geprüfte lokale Modelle inklusive exakter SHA-256-Digest-Pins
  registrieren. Die folgenden IDs und Digest-Werte sind **Beispiele**; sie
  werden nicht automatisch gefunden oder aktiviert. Die SHA-256-Digests sind
  aus der lokal überprüften Modelldatei bzw. dem eigenen Modellkatalog zu
  übernehmen (kein fremder Modelldownload). Modelle während der Ausführung
  nicht austauschen. Das Vorab-Pin-Checking ist kein transaktionaler Schutz
  gegen einen Administrator, der den lokalen Dienst parallel ändert.
- `VC_MESH_ROUTES` ist eine betreiberseitige JSON-Konfiguration; nie aus dem
  Job-Payload ableiten. Maximal acht eindeutige Routen. Beispiel:

```json
[
  {"id":"local-first","kind":"ollama_local","origin":"http://127.0.0.1:11434",
   "model":"example:1","digest":"REPLACE_WITH_VERIFIED_SHA256",
   "capabilities":["chat","code"],"timeout_ms":15000,"max_concurrency":1,
   "cost_tier":"local","trust_level":"trusted"}
]
```

Nur numerische Loopback-Adressen `127.0.0.1` und `::1` mit Port, keine
zusätzlichen URL-Teile, Redirects, DNS-Hosts, Proxys oder HTTP-Auth. Modellnamen
mit Cloud-Markierung oder Registry-/Hostpräfix werden verweigert. `GET /api/tags`
prüft das exakt konfigurierte Modell vor jeder Inferenz, einschließlich
Digest und lokaler Größenangabe. Der Adapter verwendet nur
[`POST /api/generate`](https://docs.ollama.com/api/generate), nicht `/api/pull`.
Er akzeptiert ein abgeschlossenes, schema-validiertes Textresultat mit
begrenzter Nutzungsstatistik, führt Modelltext aber niemals aus.

## Python-Vertrag

`MeshRouter.from_env()` liefert `None`, solange `VC_MESH_LOCAL_ONLY` nicht
explizit `1` ist. Ungültige aktivierte Konfigurationen führen zu `MeshError`
mit einem festen lokalen Fehlercode. Konfigurierte Instanz für die Lebenszeit
eines Worker-Prozesses wiederverwenden, damit die Limits greifen.

```python
from worker.mesh_router import MeshRouter
router = MeshRouter.from_env()
if router is not None:
    report = router.run({"mode": "cascade", "capability": "code",
                         "prompt": "Summarize this synthetic example.",
                         "max_output_tokens": 128})
```

Fan-out: `router.run({"mode":"fan_out","tasks":[{"capability":"chat","prompt":"A"},{"capability":"review","prompt":"B"}]})`.
Die Liste hat maximal vier Tasks, Ergebnisse bleiben in Eingabereihenfolge.
Bei einem Teilfehler meldet der Lauf `FAN_OUT_INCOMPLETE` statt Erfolg.
Es gibt noch keinen Synthese-/Map-Reduce-Schritt, unabhängigen Judge,
automatische Qualitätsbewertung, externe GPU-Runner oder Tensor-Sharding.
Capabilities sind explizite Betreiber-Metadaten, kein Nachweis mathematischer
Modellgüte. `snapshot()` liefert ausschließlich gemessene Prozess-Metriken,
keine Inhalte oder Credentials.

Pro Auftrag höchstens 40 Sekunden, acht reservierte Routenversuche, insgesamt
2048 reservierte Ausgabe-Tokens (auch fehlgeschlagene Versuche verbrauchen
Budget), 4096 UTF-8-Bytes pro Eingabe, 512 Ausgabe-Tokens pro Versuch und 4096
UTF-8-Bytes pro Resultat. Maximal zwei gleichzeitige Client-Verbindungen pro
Router-Instanz und ein oder zwei pro Route. Die HTTP-Anfrage nutzt eine
absolute Socket-Frist und begrenzte Antwortkörper. HTTP 429 öffnet den
Circuit sofort mit 30 bis 300 Sekunden Wartezeit (numerisches Retry-After,
sonst 30s; keine aggressive Wiederholung), zwei andere Routenfehler öffnen ihn
für 30s. Genau ein Half-open-Probeversuch pro Route; erfolgreich beantwortet
schließt er den Circuit. Nicht gemessene Routen werden nicht mit erfundenen
Latenzen bewertet. Caps gelten auf Client-Ebene und sind nicht daemonübergreifend:
Neustarts löschen Circuit-Zustand, ein hängender Ollama-Prozess könnte nach
HTTP-Abbruch weiterarbeiten. Der Betreiber muss GPU-/RAM-/Prozess-Quotas
zusätzlich auf dem Modellhost erzwingen. Es gibt keine API-Abrechnung, aber
Strom- und Hostkosten sind damit nicht gemessen.

Job-Integration darf nur auf explizit freigegebenen Workern erfolgen, weil
Job-Payload und Resultat in der bestehenden Backend-Datenbank gespeichert
werden können. Kein privates Repository, keine Zugangsdaten oder PII in einen
Job übergeben. Weder Modellantworten noch in Prompttext enthaltene Kommandos
werden als Werkzeuge ausgeführt.

## Lokale Prüfung

```sh
python3 -B -m unittest worker.test_mesh_router -v
```

Die Tests starten private HTTP-Loopback-Server und beweisen Pin-Prüfung,
Capability-Routing, Failover, 429/Timeout und Circuit-Recovery, Budget,
Antwortvalidierung, Redirect-Verweigerung, echte parallele HTTP-Verbindungen,
Routen-Concurrency und Reihenfolge. Die Antworten sind explizite Fixtures;
keine Inferenz, kein Backend-Deployment, keine Live-Provider-Abnahme. Eine
separate Live-Abnahme an einem autorisierten, netzisolierten lokalen Ollama mit
installiertem verifiziertem Modell bleibt erforderlich.
