#!/usr/bin/env python3
"""Read-only, credential-free compatibility check for the deployed Android backend."""
import argparse
import json
import sys
import urllib.error
import urllib.parse
import urllib.request

HEALTH = "/api/v1/health"
POLICY = "/api/v1/jobs/optimization-policy"
MIN_SCHEMA = (1, 3)


class NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


def endpoint(origin, path):
    origin = origin.strip()
    if any(c.isspace() or ord(c) < 32 or c in "?#\\%" for c in origin):
        raise ValueError("Ungültige Zeichen in der Serveradresse.")
    parts = urllib.parse.urlsplit(origin)
    if (parts.scheme != "https" or not parts.hostname or parts.username is not None
            or parts.password is not None or parts.path not in ("", "/")
            or parts.port == 0 or parts.netloc.endswith(":")):
        raise ValueError("Eine HTTPS-Ursprungsadresse ohne Pfad oder Zugangsdaten ist erforderlich.")
    return "https://" + parts.netloc + "/api.php?" + urllib.parse.urlencode({"route": path})


def read(origin, path):
    request = urllib.request.Request(endpoint(origin, path), headers={"Accept": "application/json", "User-Agent": "VillaComputer-Deployment-Check/1"})
    try:
        response = urllib.request.build_opener(NoRedirect()).open(request, timeout=10)
    except urllib.error.HTTPError as error:
        response = error
    with response:
        if response.headers.get_content_type() != "application/json":
            raise ValueError(f"{path}: HTTP {response.status}, Antwort ist kein JSON.")
        raw = response.read(65537)
        if len(raw) > 65536:
            raise ValueError(f"{path}: Antwort überschreitet 64 KiB.")
        body = json.loads(raw)
        if not isinstance(body, dict):
            raise ValueError(f"{path}: JSON-Objekt erwartet.")
        return response.status, body


def verify_health(health):
    problems = []
    code, body = health
    version = body.get("schema_version")
    fields = version.split(".") if isinstance(version, str) else []
    version_parts = tuple(map(int, fields)) if len(fields) == 2 and all(
        f.isascii() and f.isdigit() and len(f) <= 6 for f in fields
    ) else ()
    if (code != 200 or body.get("ok") is not True
            or body.get("service") != "VillaComputer Backend"
            or body.get("sqlite_driver") != "pdo_sqlite"):
        problems.append(f"Health: erwartete VillaComputer-JSON-Antwort mit PDO SQLite fehlt (HTTP {code}).")
    if version_parts < MIN_SCHEMA:
        label = version if version_parts else "unbekannt"
        problems.append(f"Health: Schema {label}; mindestens 1.3 erforderlich.")
    if not isinstance(body.get("capabilities"), dict):
        problems.append("Health: keine bestätigten Angaben zu Laufzeitfunktionen.")
    return problems


def verify_policy(policy):
    problems = []
    code, body = policy
    if code != 401 or body.get("ok") is not False:
        problems.append(f"Autopilot: geschützte Policy-Route muss ohne Anmeldung HTTP 401 liefern, erhalten: {code}.")
    return problems


def verify(health, policy):
    return verify_health(health) + verify_policy(policy)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("https_origin", help="HTTPS origin as configured in the Android app")
    args = parser.parse_args()
    problems = []
    for path, validate in ((HEALTH, verify_health), (POLICY, verify_policy)):
        try:
            problems.extend(validate(read(args.https_origin, path)))
        except (OSError, ValueError) as error:
            message = str(error)
            problems.append(message if message.startswith(path + ":") else f"{path}: {message}")
    if problems:
        for problem in problems:
            print(problem, file=sys.stderr)
        return 1
    print("Backend-Vertrag bestätigt (TLS, JSON, Schema und geschützte Autopilot-Route).")
    print("Keine Anmeldung, Worker-, Android- oder Release-Abnahme durchgeführt.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
