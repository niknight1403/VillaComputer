"""Pure policy tests and real local filesystem measurements; no provider calls."""
import shutil
import tempfile
import unittest
from unittest.mock import patch

if __package__:
    from .optimization import audit_resources
else:
    from optimization import audit_resources


class TestOptimizationAudit(unittest.TestCase):
    def test_real_disk_measurement(self):
        with tempfile.TemporaryDirectory() as root:
            report = audit_resources(root, {})
            expected = shutil.disk_usage(root)
            self.assertIn("workspace_disk_free_bytes", report["metrics"])
            self.assertLessEqual(abs(report["metrics"]["workspace_disk_free_bytes"] -
                                     expected.free), max(64 * 1024 * 1024, expected.total // 100))
            self.assertEqual(report["changes_applied"], [])
            self.assertEqual(report["evaluations"][0]["status"], "unavailable")
            self.assertEqual(report["evaluations"][1]["status"], "unavailable")
            self.assertIsNotNone(report["evaluations"][2]["value"])

    def test_thresholds_and_whitelist(self):
        with tempfile.TemporaryDirectory() as root:
            report = audit_resources(root, {"cpu_pct": 95, "memory_mb": 1000, "available_mb": 50},
                                     ["cpu_pressure", "memory_pressure"])
        self.assertEqual([x["status"] for x in report["evaluations"]],
                         ["review_required", "review_required"])
        self.assertTrue(all(x["proposal"] for x in report["evaluations"]))
        self.assertEqual(report["changes_applied"], [])

    def test_healthy_measurements(self):
        with tempfile.TemporaryDirectory() as root:
            report = audit_resources(root, {"cpu_pct": 10, "memory_mb": 1000, "available_mb": 500},
                                     ["cpu_pressure", "memory_pressure"])
        self.assertEqual([x["status"] for x in report["evaluations"]],
                         ["not_triggered", "not_triggered"])

    def test_missing_and_invalid_metrics_are_not_healthy(self):
        with patch.object(shutil, "disk_usage", side_effect=OSError):
            report = audit_resources(".", {"cpu_pct": True, "memory_mb": 0, "available_mb": 50})
        self.assertEqual(report["metrics"], {})
        self.assertTrue(all(x["status"] == "unavailable" for x in report["evaluations"]))

    def test_rules_reject_untrusted_actions(self):
        for rules in ("cpu_pressure", ["delete_files"], ["cpu_pressure", "cpu_pressure"], [{}]):
            with self.subTest(rules=rules), self.assertRaises(ValueError):
                audit_resources(".", {}, rules)
