import unittest

from scripts.check_deployed_backend import HEALTH, endpoint, verify


def health(version="1.3"):
    return 200, {
        "ok": True, "service": "VillaComputer Backend", "schema_version": version,
        "sqlite_driver": "pdo_sqlite", "capabilities": {"compute_workers": "OFFLINE"},
    }


class DeploymentContractTests(unittest.TestCase):
    def test_android_route_shape(self):
        self.assertEqual(endpoint("https://example.test/", HEALTH),
                         "https://example.test/api.php?route=%2Fapi%2Fv1%2Fhealth")

    def test_refuse_non_https_and_embedded_credentials(self):
        for origin in ("http://example.test", "https://a:b@example.test", "https://example.test/path"):
            with self.subTest(origin=origin), self.assertRaises(ValueError):
                endpoint(origin, HEALTH)

    def test_reject_ambiguous_origins(self):
        for suffix in (":", ":0", ":65536", ":bad", "?", "#", " a", "/..", "%20", "\nfoo"):
            with self.subTest(suffix=suffix), self.assertRaises(ValueError):
                endpoint("https://example.test" + suffix, HEALTH)

    def test_current_contract_even_if_worker_offline(self):
        self.assertEqual(verify(health(), (401, {"ok": False})), [])

    def test_exact_revision_is_required_when_requested(self):
        code, body = health()
        policy = (401, {"ok": False})
        target = "a" * 40
        self.assertIn("keine gültige Build-Revision", verify((code, body), policy, target)[0])
        body["build_revision"] = target
        self.assertEqual(verify((code, body), policy, target), [])
        self.assertIn("erwartete Build-Revision", verify((code, body), policy, "b" * 40)[0])

    def test_malformed_revision_is_never_echoed_or_accepted(self):
        code, body = health()
        policy = (401, {"ok": False})
        for invalid in ("short private text", "0" * 39, "A" * 40, "a" * 40 + "\n", [], 4):
            with self.subTest(value=invalid):
                body["build_revision"] = invalid
                self.assertEqual(verify((code, body), policy, "a" * 40),
                                 ["Health: keine gültige Build-Revision gemeldet."])

    def test_legacy_backend_and_missing_route_fail(self):
        status, body = health("1.1")
        del body["capabilities"]
        self.assertEqual(len(verify((status, body), (404, {"ok": False}))), 3)

    def test_public_policy_payload_and_malformed_version_fail(self):
        self.assertEqual(len(verify(health("broken"), (200, {"ok": True}))), 2)


if __name__ == "__main__":
    unittest.main()
