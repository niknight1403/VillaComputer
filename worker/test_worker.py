"""Exercise the CLI against a local HTTP server without external dependencies."""
import json
import os
from pathlib import Path
import subprocess
import sys
import threading
import unittest
from http.server import BaseHTTPRequestHandler, HTTPServer
from secrets import token_hex

if __package__:
    from .worker import Worker
else:
    from worker import Worker

KEY = token_hex(24)
JOB = {"id": 13, "kind": "diagnostics", "lease": token_hex(16)}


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

    def invoke(self, replies, expected=0):
        self.server.replies = list(replies)
        result = subprocess.run(
            [sys.executable, str(Path(__file__).with_name("worker.py")), "--once"],
            env=dict(os.environ, VC_BASE_URL=self.url, VC_WORKER_ID="node-1",
                     VC_WORKER_KEY=KEY), timeout=5, capture_output=True, text=True)
        self.assertNotIn(KEY, result.stdout + result.stderr)
        self.assertEqual(result.returncode, expected, result.stderr)
        return result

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
