"""Tests for the vendored tool smithy runner.

The tool itself is upstream code; these tests prove the wrapper confines it to
the workspace, keeps worker credentials away from it and reports a missing
runtime instead of pretending the tool ran.
"""
import json
import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

if __package__:
    from . import tool_runtime
else:
    import tool_runtime


class TestCatalog(unittest.TestCase):
    def test_reports_the_real_catalog(self):
        report = tool_runtime.catalog()
        self.assertEqual(report["status"], tool_runtime.OK)
        self.assertEqual(report["version"], "1.1.0")
        ids = [tool["id"] for tool in report["tools"]]
        self.assertEqual(ids, ["inventory", "json-check", "git-check"])
        self.assertTrue(all(tool["read_only"] for tool in report["tools"]))

    def test_reports_a_missing_runtime(self):
        with patch.object(tool_runtime, "node_runtime", return_value=None):
            self.assertEqual(tool_runtime.catalog()["status"], tool_runtime.RUNTIME_MISSING)


class TestRunTool(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name).resolve()
        (self.root / "package.json").write_text(json.dumps(
            {"name": "demo-project", "scripts": {"build": "tsc", "lint": "eslint", "other": "x"}}))
        (self.root / "pyproject.toml").write_text("[project]\nname = 'demo'\n")

    def run_tool(self, tool, project=".", base=None):
        return tool_runtime.run_tool(tool, project, str(base or self.root))

    def test_inventory_reports_real_manifests(self):
        report = self.run_tool("inventory")
        self.assertEqual(report["status"], tool_runtime.OK)
        self.assertEqual(report["tool"], "inventory")
        self.assertEqual(report["tool_version"], "1.1.0")
        result = report["result"]
        self.assertEqual(result["project"], self.root.name)  # upstream reports the directory name
        self.assertEqual(sorted(result["files"]), ["package.json", "pyproject.toml"])
        self.assertEqual(sorted(result["scripts"]), ["build", "lint"])

    def test_json_check_passes_through_a_real_finding(self):
        (self.root / "app.json").write_text("{not json")
        report = self.run_tool("json-check")
        self.assertEqual(report["status"], tool_runtime.OK)
        self.assertIs(report["result"]["ok"], False)
        self.assertEqual(report["result"]["failed"], ["app.json"])

    def test_refuses_a_path_outside_the_workspace(self):
        for project in ("..", "/etc", "../.."):
            with self.subTest(project=project):
                self.assertEqual(self.run_tool("inventory", project)["status"],
                                 tool_runtime.OUTSIDE_WORKSPACE)

    def test_refuses_a_missing_directory(self):
        self.assertEqual(self.run_tool("inventory", "nope")["status"], tool_runtime.NOT_A_DIRECTORY)

    def test_refuses_an_unknown_tool(self):
        for tool in ("shell", "rm-rf", "INVENTORY", "inventory ", "", None):
            with self.subTest(tool=tool):
                self.assertEqual(self.run_tool(tool)["status"], tool_runtime.UNKNOWN_TOOL)

    def test_reports_a_missing_runtime(self):
        with patch.object(tool_runtime, "node_runtime", return_value=None):
            self.assertEqual(self.run_tool("inventory")["status"], tool_runtime.RUNTIME_MISSING)

    def test_child_never_sees_worker_credentials(self):
        with patch.dict(os.environ, {"VC_WORKER_KEY": "s" * 32, "VC_ADMIN_BOOTSTRAP_TOKEN": "t" * 32,
                                     "FREE_ROUTE_HUNTER_API_KEY": "k" * 32}):
            environment = tool_runtime._clean_environment()
        self.assertNotIn("VC_WORKER_KEY", environment)
        self.assertNotIn("VC_ADMIN_BOOTSTRAP_TOKEN", environment)
        self.assertNotIn("FREE_ROUTE_HUNTER_API_KEY", environment)
        self.assertIn("PATH", environment)


if __name__ == "__main__":
    unittest.main()
