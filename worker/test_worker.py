"""Exercise the CLI against a local HTTP server without external dependencies."""
import io
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import threading
import unittest
from unittest.mock import patch
from http.server import BaseHTTPRequestHandler, HTTPServer
from secrets import token_hex

if __package__:
    from .worker import Worker, linux_metrics
else:
    from worker import Worker, linux_metrics

KEY = token_hex(24)
CODE = token_hex(32)
DEVICE_KEY = token_hex(32)
JOB = {"id": 13, "kind": "diagnostics", "lease": token_hex(16)}


class TestTelemetry(unittest.TestCase):
    def test_linux_samples(self):
        readings = [io.StringIO("cpu 10 0 0 100 8 0 0 0 1 0\n"),
                    io.StringIO("cpu 35 0 0 150 33 0 0 0 20 0\n"),
                    io.StringIO("MemTotal: 8192 kB\nMemAvailable:  4097 kB\n")]
        with patch("builtins.open", side_effect=readings):
            self.assertEqual(linux_metrics(8), {"cpu_pct": 25, "available_mb": 4})

    def test_optional_samples(self):
        with patch("builtins.open", side_effect=PermissionError):
            self.assertEqual(linux_metrics(8), {})
        readings = [io.StringIO("cpu 1 0 0 10"), io.StringIO("cpu 1 0 0 10"),
                    io.StringIO("MemAvailable: 9216 kB")]
        with patch("builtins.open", side_effect=readings):
            self.assertEqual(linux_metrics(8), {})


class Handler(BaseHTTPRequestHandler):
    def log_message(self, *args):
        pass

    def do_POST(self):
        body = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
        self.server.requests.append((self.path, self.headers["Authorization"], body))
        status, response = self.server.replies.pop(0)
        self.send_response(status)
        if status == 307:
            self.send_header("Location", "/redirect")
        self.end_headers()
        self.wfile.write(json.dumps(response).encode())


class TestWorker(unittest.TestCase):
    def setUp(self):
        server = self.server = HTTPServer(("127.0.0.1", 0), Handler)
        self.url = f"http://127.0.0.1:{server.server_port}"
        server.requests = []
        thread = threading.Thread(target=server.serve_forever, args=(0.02,))
        thread.start()
        self.addCleanup(server.server_close)
        self.addCleanup(thread.join)
        self.addCleanup(server.shutdown)

    def invoke(self, replies, expected=0, mode="--once", key_file=None):
        self.server.replies = list(replies)
        env = {k: v for k, v in os.environ.items() if not k.startswith("VC_")}
        env.update(VC_BASE_URL=self.url, VC_WORKER_ID="node-1")
        if key_file:
            env["VC_KEY_FILE"] = str(key_file)
        else:
            env["VC_WORKER_KEY"] = KEY
        if mode == "--enroll":
            env["VC_ENROLL_CODE"] = CODE
        result = subprocess.run(
            [sys.executable, str(Path(__file__).with_name("worker.py")), mode],
            env=env, timeout=5, capture_output=True, text=True)
        for secret in (KEY, CODE, DEVICE_KEY):
            self.assertNotIn(secret, result.stdout + result.stderr)
        self.assertEqual(result.returncode, expected, result.stderr)
        return result

    @unittest.skipUnless(os.name == "posix", "POSIX key files")
    def test_enrollment_then_poll(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "key"
            self.invoke([(201, {"ok": True, "key": DEVICE_KEY})],
                        mode="--enroll", key_file=path)
            self.assertEqual(self.server.requests, [
                ("/api/v1/compute/enroll", "Bearer " + CODE, {"worker": "node-1"})])
            self.assertEqual(path.stat().st_mode & 0o777, 0o600)
            self.assertEqual(path.read_text().strip(), DEVICE_KEY)
            self.invoke([(200, {"ok": True, "job": None})], key_file=path)
            self.assertEqual(self.server.requests[-1][1], "Bearer " + DEVICE_KEY)
            self.invoke([], expected=1, mode="--enroll", key_file=path)
            self.assertEqual(path.read_text().strip(), DEVICE_KEY)
            path.chmod(0o644)
            self.invoke([], expected=2, key_file=path)
            self.assertEqual(len(self.server.requests), 2)

    @unittest.skipUnless(os.name == "posix", "POSIX key files")
    def test_enrollment_rejection(self):
        self.invoke([], expected=2, mode="--enroll")
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "key"
            for response in [(401, {"error": CODE}), (201, {"ok": True, "key": "bad"}),
                             (200, {"ok": True, "key": DEVICE_KEY})]:
                self.invoke([response], expected=1, mode="--enroll", key_file=path)
                self.assertFalse(path.exists())

    def test_roundtrip(self):
        self.invoke([(200, {"ok": True, "job": JOB}), (200, {"ok": True})])
        heartbeat, result = self.server.requests
        for path, auth, body in (heartbeat, result):
            self.assertEqual(auth, "Bearer " + KEY)
            self.assertEqual(body["worker"], "node-1")
        self.assertEqual(heartbeat[0], "/api/v1/compute/heartbeat")
        self.assertEqual(result[0], "/api/v1/compute/result")
        self.assertEqual(result[2]["id"], JOB["id"])
        self.assertEqual(result[2]["lease"], JOB["lease"])
        self.assertLessEqual(len(result[2]["output"].encode()), 2048)
        output = json.loads(result[2]["output"])
        self.assertEqual(output["cpu_count"], os.cpu_count())
        self.assertEqual(output["memory_mb"], heartbeat[2]["memory_mb"])
        self.assertGreaterEqual(output["memory_mb"], 0)
        for field, limit in [("cpu_pct", 100), ("available_mb", output["memory_mb"])]:
            if field in heartbeat[2]:
                self.assertEqual(heartbeat[2][field], output[field])
                self.assertIs(type(output[field]), int)
                self.assertTrue(0 <= output[field] <= limit)

    def test_idle(self):
        self.invoke([(200, {"ok": True, "job": None})])
        self.assertEqual(len(self.server.requests), 1)

    def test_rejects_bad_jobs_and_redirects(self):
        for status, reply in [
            (307, {}), (401, {"error": KEY}), (200, {"ok": True}),
            (200, {"ok": True, "job": dict(JOB, lease="")}),
            (200, {"ok": True, "job": dict(JOB, id=True)}),
            (200, {"ok": True, "job": dict(JOB, kind="shell")}),
        ]:
            with self.subTest(status=status):
                self.server.requests.clear()
                self.invoke([(status, reply), (200, {"ok": True})], expected=1)
                self.assertEqual(len(self.server.requests), 1)

    def test_result_rejected(self):
        self.invoke([(200, {"ok": True, "job": JOB}), (409, {})], expected=1)

    def test_configuration(self):
        for origin in ["https://example.org", "http://localhost:8000/", "http://[::1]"]:
            Worker(origin, "node-1", KEY)
        for origin in ["http://example.org", "http://192.168.10.1", "https://x/path",
                       "https://x#part", "https://user:pass@example.org", "http://"]:
            with self.assertRaises(ValueError):
                Worker(origin, "node-1", KEY)
        for worker, key in [("bad/id", KEY), ("good", "short"), ("good", KEY + "\n")]:
            with self.assertRaises(ValueError):
                Worker(self.url, worker, key)
