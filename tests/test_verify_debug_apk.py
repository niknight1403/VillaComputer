import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from scripts.verify_debug_apk import inspect, parse_badging, parse_signing, upgrade_evidence, verify_build_metadata


BADGING = """package: name='com.villacomputer.app.debug' versionCode='5' versionName='1.0.1-beta.4' platformBuildVersionName='15'
sdkVersion:'26'
application-debuggable
"""
SIGNING = """Verifies
Verified using v2 scheme (APK Signature Scheme v2): true
Verified using v3 scheme (APK Signature Scheme v3): true
Number of signers: 1
Signer #1 certificate SHA-256 digest: """ + "a" * 64 + "\n"


class DebugApkEvidenceTest(unittest.TestCase):
    def test_extracts_only_debug_identity_and_verified_certificate(self):
        self.assertEqual(parse_badging(BADGING)["version_code"], 5)
        self.assertEqual(parse_signing(SIGNING), {
            "signer_sha256": "a" * 64, "verified_schemes": ["v2", "v3"],
        })

    def test_rejects_production_package_ambiguous_or_nondebug_manifest(self):
        for bad in (BADGING.replace(".app.debug", ".app"), BADGING + BADGING,
                    BADGING.replace("application-debuggable", "")):
            with self.subTest(bad=bad), self.assertRaises(ValueError):
                parse_badging(bad)

    def test_rejects_missing_modern_scheme_or_ambiguous_signer(self):
        for bad in (SIGNING.replace(": true", ": false"),
                    SIGNING.replace("Number of signers: 1", "Number of signers: 2"),
                    SIGNING + "Signer #2 certificate SHA-256 digest: " + "b" * 64):
            with self.subTest(bad=bad), self.assertRaises(ValueError):
                parse_signing(bad)

    def test_build_tools_r37_format_and_differing_scheme_certificates(self):
        r37 = SIGNING.replace("Signer #1 certificate", "V2 Signer: certificate")
        self.assertEqual(parse_signing(r37)["signer_sha256"], "a" * 64)
        identical = r37 + "V3 Signer: certificate SHA-256 digest: " + "a" * 64
        self.assertEqual(parse_signing(identical)["signer_sha256"], "a" * 64)
        for ambiguous in (
            r37 + "V3 Signer: certificate SHA-256 digest: " + "b" * 64,
            r37 + "V2 Signer: certificate SHA-256 digest: " + "a" * 64,
            r37 + "Verified using v3.1 scheme (APK Signature Scheme v3.1): true",
        ):
            with self.assertRaises(ValueError):
                parse_signing(ambiguous)

    @patch("scripts.verify_debug_apk.tool_output")
    def test_wrong_expected_sha_fails_before_invoking_tools(self, tool):
        with tempfile.TemporaryDirectory() as d:
            apk = Path(d) / "app-debug.apk"
            apk.write_bytes(b"fixture")
            with self.assertRaisesRegex(ValueError, "Prüfsumme"):
                inspect(apk, Path(d), "0" * 64)
        tool.assert_not_called()

    def test_gradle_metadata_must_match_exactly_one_apk_and_version(self):
        with tempfile.TemporaryDirectory() as d:
            path = Path(d) / "output-metadata.json"
            element = {"type": "SINGLE", "filters": [], "outputFile": "app-debug.apk", "versionCode": 5,
                       "versionName": "1.0.1-beta.4"}
            data = {"variantName": "debug", "applicationId": "com.villacomputer.app.debug", "elements": [element]}
            apk = {**parse_badging(BADGING), "file": "app-debug.apk"}
            path.write_text(json.dumps(data))
            verify_build_metadata(path, apk)
            for key, bad in [("outputFile", "renamed.apk"), ("versionCode", 4), ("versionName", "other"),
                             ("filters", [{"filterType": "ABI", "value": "arm64-v8a"}])]:
                path.write_text(json.dumps({**data, "elements": [{**element, key: bad}]}))
                with self.subTest(field=key), self.assertRaises(ValueError):
                    verify_build_metadata(path, apk)

    def test_upgrade_requires_same_signer_and_increased_version_code(self):
        previous = {**parse_badging(BADGING), **parse_signing(SIGNING)}
        self.assertTrue(upgrade_evidence(previous, {**previous, "version_code": 6})["static_policy_passed"])
        result = upgrade_evidence(previous, {**previous, "signer_sha256": "b" * 64})
        self.assertFalse(result["static_policy_passed"])
        self.assertEqual(result["reasons"], [
            "different_signing_certificate", "version_code_not_increased",
        ])
