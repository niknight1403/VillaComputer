#!/usr/bin/env python3
"""Verify a VillaComputer debug APK and optionally compare a known debug predecessor."""
import argparse
import hashlib
import json
from pathlib import Path
import re
import subprocess
import sys

PACKAGE = "com.villacomputer.app.debug"
SHA256 = re.compile(r"[0-9a-f]{64}")
REVISION = re.compile(r"[0-9a-f]{40}")
PACKAGE_LINE = re.compile(
    r"package: name='([a-zA-Z0-9_.]+)' versionCode='([0-9]{1,10})' versionName='([^'\x00-\x1f]{1,120})'(?: .*)?"
)
CERT_LINE = re.compile(
    r"(Signer #1 |V[23] Signer: )certificate SHA-256 digest: ([0-9a-fA-F]{64})"
)
ANY_CERT = re.compile(r".*Signer.*certificate SHA-256 digest: .*")


def fail_unless(condition, message):
    if not condition:
        raise ValueError(message)


def tool_output(tools, name, *args):
    exe = (tools / name).resolve()
    try:
        return subprocess.run(
            [str(exe), *args], check=True, capture_output=True, timeout=60, text=True,
            encoding="utf-8", errors="replace",
        ).stdout
    except (OSError, subprocess.SubprocessError) as error:
        raise ValueError(f"{name}: APK-Prüfung nicht erfolgreich.") from error


def parse_badging(output):
    lines = output.splitlines()
    packages = [line for line in lines if line.startswith("package:")]
    row = PACKAGE_LINE.fullmatch(packages[0]) if len(packages) == 1 else None
    fail_unless(row is not None, "Die APK-Paketdaten fehlen oder sind mehrdeutig.")
    package, code, name = row.groups()
    fail_unless(package == PACKAGE and lines.count("application-debuggable") == 1,
                "Nur die separate, debugfähige VillaComputer-Test-APK ist zulässig.")
    fail_unless(1 <= int(code) <= 2100000000, "Ungültiger Android-VersionCode.")
    return {"package": package, "version_code": int(code), "version_name": name}


def parse_signing(output):
    lines = output.splitlines()
    cert_rows = [line for line in lines if ANY_CERT.fullmatch(line)]
    matches = [CERT_LINE.fullmatch(line) for line in cert_rows]
    fail_unless(lines.count("Number of signers: 1") == 1 and matches and all(matches),
                "Genau ein eindeutig lesbares Signaturzertifikat wird erwartet.")
    certificates = [match.groups() for match in matches]
    labels = [label for label, _ in certificates]
    fingerprints = {digest.lower() for _, digest in certificates}
    fail_unless(len(set(labels)) == len(labels) and len(fingerprints) == 1
                and ("Signer #1 " not in labels or len(labels) == 1),
                "Widersprüchliche Signaturzertifikate oder doppelte Einträge.")
    schemes = [f"v{n}" for n in (2, 3) if any(
        line.startswith(f"Verified using v{n} scheme ") and line.endswith(": true") for line in lines
    )]
    fail_unless(bool(schemes), "Mindestens APK-Signaturschema v2 oder v3 muss verifiziert sein.")
    fail_unless(not any(line.startswith(("Verified using v3.1 scheme ", "Verified using v3.2 scheme "))
                        and line.endswith(": true") for line in lines),
                "Signaturlinien mit Schlüsselrotation sind nicht Teil dieser Debug-Prüfung.")
    return {"signer_sha256": next(iter(fingerprints)), "verified_schemes": schemes}


def inspect(apk, tools, expected_sha=None):
    before = sha256(apk)
    if expected_sha is not None:
        fail_unless(before == expected_sha, "Die APK-Prüfsumme stimmt nicht mit dem Sollwert überein.")
    metadata = parse_badging(tool_output(tools, "aapt", "dump", "badging", str(apk.resolve())))
    signing = parse_signing(tool_output(tools, "apksigner", "verify", "--verbose",
                                        "--print-certs", str(apk.resolve())))
    fail_unless(sha256(apk) == before, "APK wurde während der Prüfung verändert.")
    return {"file": apk.name, "sha256": before, **metadata, **signing}


def sha256(path):
    h = hashlib.sha256()
    with path.open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            h.update(chunk)
    return h.hexdigest()


def verify_build_metadata(path, actual):
    with path.open("r", encoding="utf-8") as f:
        data = json.load(f)
    fail_unless(isinstance(data, dict) and data.get("variantName") == "debug"
                and data.get("applicationId") == actual["package"], "Gradle-Variante ist nicht die erwartete Debug-APK.")
    elements = data.get("elements")
    fail_unless(isinstance(elements, list) and len(elements) == 1 and isinstance(elements[0], dict),
                "Die Debug-Variante muss genau eine APK erzeugen.")
    element = elements[0]
    fail_unless(element.get("type") == "SINGLE" and element.get("filters") == []
                and element.get("outputFile") == actual["file"]
                and type(element.get("versionCode")) is int
                and element["versionCode"] == actual["version_code"]
                and element.get("versionName") == actual["version_name"],
                "Gradle-Ausgabe und das tatsächlich verifizierte APK stimmen nicht überein.")


def upgrade_evidence(previous, candidate):
    reasons = []
    if candidate["package"] != previous["package"]:
        reasons.append("different_package")
    if candidate["signer_sha256"] != previous["signer_sha256"]:
        reasons.append("different_signing_certificate")
    if candidate["version_code"] <= previous["version_code"]:
        reasons.append("version_code_not_increased")
    return {"static_policy_passed": not reasons, "reasons": reasons, "previous": previous}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("apk", type=Path)
    parser.add_argument("--tools-dir", type=Path, required=True, help="Android SDK build-tools directory")
    parser.add_argument("--source-revision", help="Full Git SHA from verified CI metadata; not read from the APK")
    parser.add_argument("--gradle-metadata", type=Path)
    parser.add_argument("--expected-sha256")
    parser.add_argument("--previous-debug-apk", type=Path)
    parser.add_argument("--previous-sha256")
    parser.add_argument("--require-upgrade", action="store_true",
                        help="Return failure unless the static same-certificate upgrade policy passes")
    args = parser.parse_args()
    if args.source_revision is not None and not REVISION.fullmatch(args.source_revision):
        parser.error("--source-revision verlangt eine vollständige Git-SHA-1.")
    if (args.previous_debug_apk is None) != (args.previous_sha256 is None):
        parser.error("Die vorherige Test-APK benötigt einen separat erhaltenen SHA-256-Sollwert.")
    if args.require_upgrade and args.previous_debug_apk is None:
        parser.error("--require-upgrade benötigt eine verifizierbare vorherige APK.")
    for digest in (args.expected_sha256, args.previous_sha256):
        if digest is not None and not SHA256.fullmatch(digest):
            parser.error("Ein SHA-256-Sollwert muss aus 64 Kleinbuchstaben/Hex-Ziffern bestehen.")
    try:
        actual = inspect(args.apk, args.tools_dir, args.expected_sha256)
        if args.gradle_metadata is not None:
            verify_build_metadata(args.gradle_metadata, actual)
        previous = inspect(args.previous_debug_apk, args.tools_dir, args.previous_sha256) if args.previous_debug_apk else None
    except (OSError, ValueError) as error:
        print(f"APK-Abnahme fehlgeschlagen: {error}", file=sys.stderr)
        return 1
    upgrade = upgrade_evidence(previous, actual) if previous is not None else None
    print(json.dumps({
        "build_type": "debug_test_only",
        "source_revision_from_ci": args.source_revision,
        "revision_embedded_in_apk_verified": False,
        "apk": actual,
        "gradle_metadata_matched": args.gradle_metadata is not None,
        "upgrade": upgrade,
        "device_install_tested": False,
        "release_eligible": False,
    }, sort_keys=True, indent=2))
    return 2 if args.require_upgrade and not (upgrade and upgrade["static_policy_passed"]) else 0


if __name__ == "__main__":
    sys.exit(main())
