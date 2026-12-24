"""Read-only catalog, trust-boundary and real version-probe tests."""
import hashlib
import json
import os
from pathlib import Path
import shutil
import sys
import tempfile
import time
import unittest
from unittest.mock import patch

if __package__:
    from . import tool_forge as forge
else:
    import tool_forge as forge


class ToolForgeTests(unittest.TestCase):
    def setUp(self):
        scratch = tempfile.TemporaryDirectory()
        self.addCleanup(scratch.cleanup)
        self.root = Path(scratch.name).resolve()

    def _audit(self, project="."):
        return forge.audit_toolchain(project, self.root)

    def test_fixed_inventory_no_manifest_contents_or_path_leak(self):
        nested = self.root / "nested-private-repository-name" / "app" / "src" / "main"
        nested.mkdir(parents=True)
        (nested / "AndroidManifest.xml").write_text("SENSITIVE_SECRET_VALUE")
        (self.root / "package.json").write_text("SENSITIVE_SECRET_VALUE")
        (self.root / "pnpm-lock.yaml").touch()
        (self.root / "build.gradle.kts").touch()
        (self.root / "server.php").touch()
        # Pinned commands are independent of project manifest content.
        with patch.object(forge.shutil, "which", return_value=None):
            report = self._audit()
        self.assertEqual(report["status"], "OK")
        self.assertEqual(report["project_stacks"], ["android", "gradle", "node", "php", "pnpm"])
        tools = {item["id"]: item for item in report["tools"]}
        self.assertTrue(tools["java"]["required"])
        self.assertTrue(tools["pnpm"]["required"])
        self.assertFalse(tools["npm"]["required"])
        self.assertFalse(tools["composer"]["required"])
        self.assertEqual(tools["gradle"]["install_status"], "BLOCKED_APPROVAL")
        self.assertFalse(report["install_performed"])
        serialized = json.dumps(report)
        self.assertLess(len(serialized), 16_384)
        self.assertNotIn("SENSITIVE", serialized)
        self.assertNotIn("nested-private", serialized)
        self.assertNotIn(str(self.root), serialized)

    def test_paths_and_symlink_escape_are_refused(self):
        another = tempfile.TemporaryDirectory()
        self.addCleanup(another.cleanup)
        outside = Path(another.name)
        (outside / "Cargo.toml").touch()
        (outside / "rust.rs").touch()
        (self.root / "external").symlink_to(outside, target_is_directory=True)
        self.assertEqual(self._audit("external")["status"], "OUTSIDE_WORKSPACE")
        self.assertEqual(self._audit("../outside")["status"], "OUTSIDE_WORKSPACE")
        self.assertEqual(self._audit(str(self.root))["status"], "OUTSIDE_WORKSPACE")
        self.assertEqual(self._audit("absent")["status"], "NOT_A_DIRECTORY")
        self.assertEqual(self._audit(None)["status"], "FAILED")
        self.assertEqual(self._audit("\x00")["status"], "FAILED")
        with patch.object(forge.shutil, "which", return_value=None):
            self.assertNotIn("rust", self._audit()["project_stacks"])

    def test_workspace_binary_quarantined_never_invoked(self):
        executable = self.root / "git"
        executable.write_text("#!/bin/sh\necho inappropriate\n")
        executable.chmod(0o700)
        with patch.object(forge.shutil, "which", side_effect=lambda name: str(executable) if name == "git" else None), patch.object(forge, "_probe") as probe:
            report = self._audit()
        git = report["tools"][0]
        self.assertEqual((git["status"], git["install_status"], git["version"]),
                         ("QUARANTINED", "BLOCKED_TRUST", None))
        probe.assert_not_called()

    def test_relative_path_from_host_search_is_not_executed(self):
        with patch.object(forge.shutil, "which", return_value="./git"), patch.object(forge, "_probe") as probe:
            result = self._audit()
        self.assertTrue(all(tool["status"] == "QUARANTINED" for tool in result["tools"]))
        probe.assert_not_called()

    def test_scan_is_bounded_and_reports_truncation(self):
        for name in ("package.json", "requirements.txt", "Cargo.toml"):
            (self.root / name).touch()
        with patch.object(forge, "MAX_ENTRIES", 1), patch.object(forge.shutil, "which", return_value=None):
            report = self._audit()
        self.assertTrue(report["scan_truncated"])
        self.assertLessEqual(len(report["project_stacks"]), 1)

    def test_unverified_installer_does_not_run(self):
        executable = self.root / "gradle"
        executable.write_text("binary")
        # Exercise branch given a hypothetical protected local executable;
        # actual protected-path enforcement is tested separately above.
        tool = next(t for t in forge.TOOLS if t.id == "gradle")
        with patch.object(forge, "_protected", return_value=True), patch.object(forge.shutil, "which", return_value=str(executable)), patch.object(forge, "_probe") as probe:
            result = forge._row(tool, True, time.monotonic() + 2, "/usr/bin")
        self.assertEqual(result["status"], "UNVERIFIED")
        self.assertEqual(result["health_check"], "NOT_RUN")
        self.assertEqual(result["provenance_sha256"], hashlib.sha256(b"binary").hexdigest())
        probe.assert_not_called()

    def test_global_probe_budget_is_visible(self):
        with patch.object(forge.shutil, "which") as locate:
            row = forge._row(forge.TOOLS[0], True, time.monotonic() - 1, "/usr/bin")
        self.assertEqual((row["status"], row["health_check"]), ("TIMEOUT", "BUDGET_EXHAUSTED"))
        locate.assert_not_called()

    def test_real_installed_git_version_and_binary_fingerprint(self):
        location = shutil.which("git")
        if not location:
            self.skipTest("No git installed on this image")
        path = Path(location).resolve(strict=True)
        if not forge._protected(path):
            self.skipTest("OS trust boundary does not allow this host's git binary")
        row = forge._row(forge.TOOLS[0], True, time.monotonic() + 10, forge._trusted_search_path())
        self.assertEqual(row["status"], "READY")
        self.assertRegex(row["version"], r"^\d+\.\d+")
        with path.open("rb") as source:
            self.assertEqual(row["provenance_sha256"], hashlib.file_digest(source, "sha256").hexdigest()
                             if hasattr(hashlib, "file_digest") else hashlib.sha256(source.read()).hexdigest())
        self.assertEqual(row["health_check"], "VERSION_OK")

    def _internal_probe(self, code, limit=2):
        """Use only local synthetic Python commands to exercise fault handling."""
        test = forge.Tool("fixture", "python", (), (), ("-I", "-c", code))
        return forge._probe(Path(sys.executable), test, time.monotonic() + limit, "/usr/bin:/bin")

    def test_probe_environment_never_inherits_credentials_or_project_home(self):
        with patch.dict(os.environ, {"VC_WORKER_KEY": "PRIVATE_WORKER_KEY", "EXPLABS_API_KEY": "SECRET", "HOME": str(self.root), "PYTHONPATH": str(self.root)}):
            status, version = self._internal_probe(
                "import os; assert 'VC_WORKER_KEY' not in os.environ; "
                "assert 'EXPLABS_API_KEY' not in os.environ; assert 'PYTHONPATH' not in os.environ; "
                "assert os.getcwd()==os.environ['HOME']; assert not os.listdir('.'); print('1.2.3')")
        self.assertEqual((status, version), ("READY", "1.2.3"))

    def test_probe_timeout_output_cap_bad_exit_and_bad_version(self):
        with patch.object(forge, "PROBE_SECONDS", 0.1):
            self.assertEqual(self._internal_probe("import time; time.sleep(10)"), ("TIMEOUT", None))
        with patch.object(forge, "MAX_OUTPUT", 100):
            self.assertEqual(self._internal_probe("print('x'*5000)"), ("FAILED", None))
        self.assertEqual(self._internal_probe("raise SystemExit(4)"), ("FAILED", None))
        self.assertEqual(self._internal_probe("print('PRIVATE_OUTPUT')"), ("UNVERIFIED", None))


if __name__ == "__main__":
    unittest.main()
