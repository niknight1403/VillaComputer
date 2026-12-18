import json
import subprocess
import sys
import threading
import unittest
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path

SCRIPT = Path(__file__).resolve().parent.parent / "scripts" / "verify_container_health.py"
REVISION = "a" * 40


def health(**overrides):
    body = {
        "ok": True, "service": "VillaComputer Backend", "status": "DEGRADED",
        "schema_version": "1.3", "sqlite_driver": "pdo_sqlite",
        "build_revision": REVISION,
        "capabilities": {"compute_workers": "NOT_CONFIGURED",
                         "llm_inference": "NOT_CONFIGURED", "job_execution": "NOT_AVAILABLE"},
    }
    body.update(overrides)
    return body


class Handler(BaseHTTPRequestHandler):
    def log_message(self, *args):
        pass

    def do_GET(self):
        if "/api/v1/state" in self.path:
            self.reply(401, {"ok": False, "error": "Nicht autorisiert"})
        else:
            self.reply(200, self.server.body)

    def reply(self, status, payload):
        data = json.dumps(payload).encode()
        self.send_response(status)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)


class ContainerHealthTests(unittest.TestCase):
    def setUp(self):
        server = self.server = HTTPServer(("127.0.0.1", 0), Handler)
        self.origin = f"http://127.0.0.1:{server.server_port}"
        thread = threading.Thread(target=server.serve_forever, args=(0.02,))
        thread.start()
        self.addCleanup(server.server_close)
        self.addCleanup(thread.join)
        self.addCleanup(server.shutdown)

    def run_script(self, *args):
        return subprocess.run([sys.executable, "-B", str(SCRIPT), self.origin, *args],
                              capture_output=True, text=True, timeout=60)

    def test_accepts_a_healthy_container_with_the_built_revision(self):
        self.server.body = health()
        result = self.run_script(REVISION)
        self.assertEqual(result.returncode, 0, result.stderr)

    def test_rejects_a_container_that_advertises_a_worker_it_has_not_got(self):
        self.server.body = health(capabilities={"compute_workers": "ONLINE",
                                                "llm_inference": "NOT_CONFIGURED",
                                                "job_execution": "DIAGNOSTICS_ONLY"})
        result = self.run_script(REVISION)
        self.assertEqual(result.returncode, 1)
        self.assertIn("compute_workers", result.stderr)

    def test_rejects_a_container_without_the_built_revision(self):
        self.server.body = health()
        result = self.run_script("b" * 40)
        self.assertEqual(result.returncode, 1)
        self.assertIn("build_revision", result.stderr)

    def test_rejects_a_container_whose_protected_route_is_open(self):
        self.server.body = health()

        class Open(Handler):
            def do_GET(self):
                self.reply(200, {"ok": True})

        self.server.RequestHandlerClass = Open
        result = self.run_script(REVISION)
        self.assertEqual(result.returncode, 1)
        self.assertIn("expected 401", result.stderr)


if __name__ == "__main__":
    unittest.main()
