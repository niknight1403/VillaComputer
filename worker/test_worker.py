"""Exercise the CLI against a local HTTP server without external dependencies."""
import errno
import http.client
import io
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import threading
import unittest
from contextlib import contextmanager
from unittest.mock import Mock, patch
from http.server import BaseHTTPRequestHandler, HTTPServer
from secrets import token_hex

if __package__:
    from .worker import ProtocolError, Worker, analyze_files, linux_metrics
else:
    from worker import ProtocolError, Worker, analyze_files, linux_metrics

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

    def test_cpu_counter_regression_does_not_publish_a_percentage(self):
        for latest in ("cpu 99 0 0 150 8 0 0 0", "cpu 150 0 0 150 7 0 0 0"):
            with self.subTest(latest=latest):
                readings = [io.StringIO("cpu 100 0 0 100 8 0 0 0"),
                            io.StringIO(latest), io.StringIO("MemAvailable: 4096 kB")]
                with patch("builtins.open", side_effect=readings):
                    self.assertEqual(linux_metrics(8), {"available_mb": 4})

    def test_inconsistent_cpu_counter_width_keeps_memory_measurement(self):
        readings = [io.StringIO("cpu 10 0 0 100"), io.StringIO("cpu 35 0 0 150 8"),
                    io.StringIO("MemAvailable: 4096 kB")]
        with patch("builtins.open", side_effect=readings):
            self.assertEqual(linux_metrics(8), {"available_mb": 4})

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
        data = response if isinstance(response, bytes) else json.dumps(response).encode()
        extra = getattr(self.server, "response_length_extra", None)
        if extra is not None:
            self.send_header("Content-Length", str(len(data) + extra))
        self.end_headers()
        self.wfile.write(data)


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

    def invoke(self, replies, expected=0, mode="--once", key_file=None, extra_env=None):
        self.server.replies = list(replies)
        env = {k: v for k, v in os.environ.items() if not k.startswith("VC_")}
        env.update(VC_BASE_URL=self.url, VC_WORKER_ID="node-1")
        env.update(extra_env or {})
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
    def test_malformed_enrollment_reply_is_not_a_credential_error(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "key"
            r = self.invoke([(201, b"<html>fixture marker</html>")],
                            expected=1, mode="--enroll", key_file=path)
            self.assertEqual(r.stderr.strip(), "Worker setup failed: Invalid server JSON response")
            self.assertFalse(path.exists())
            self.assertEqual([x[0] for x in self.server.requests], ["/api/v1/compute/enroll"])

    @unittest.skipUnless(os.name == "posix", "POSIX key files")
    def test_short_enrollment_reply_cannot_install_a_key(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "key"
            self.server.response_length_extra = 1
            r = self.invoke([(201, {"ok": True, "key": DEVICE_KEY})],
                            expected=1, mode="--enroll", key_file=path)
            self.assertEqual(r.stderr.strip(), "Worker setup failed: IncompleteRead")
            self.assertFalse(path.exists())
            self.assertEqual([x[0] for x in self.server.requests], ["/api/v1/compute/enroll"])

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

    def test_legacy_result_is_redelivered_unchanged_after_gateway_failure(self):
        outcome = self.invoke([(200, {"ok": True, "job": JOB}), (503, {}), (200, {"ok": True})])
        self.assertIn("completed diagnostics", outcome.stdout)
        heartbeat, first, second = self.server.requests
        self.assertEqual(heartbeat[0], "/api/v1/compute/heartbeat")
        self.assertEqual(first[0], "/api/v1/compute/result")
        self.assertEqual(first, second)

    def test_legacy_result_delivery_is_bounded_and_never_retries_heartbeat(self):
        outcome = self.invoke([(200, {"ok": True, "job": JOB}), (502, {}), (504, {})], expected=1)
        self.assertNotIn("completed diagnostics", outcome.stdout)
        self.assertEqual(len(self.server.requests), 3)
        self.assertEqual(self.server.requests[1], self.server.requests[2])
        self.server.requests.clear()
        self.invoke([(503, {})], expected=1)
        self.assertEqual([x[0] for x in self.server.requests], ["/api/v1/compute/heartbeat"])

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
        self.assertEqual(len(self.server.requests), 2)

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


def generic_job(**overrides):
    job = {"id": "job-1", "kind": "file_analysis", "state": "LEASED", "attempts": 1,
           "max_attempts": 3, "lease_expires_at": 0, "payload": {"root": "."},
           "checkpoint_seq": 0, "resume_from": None}
    job.update(overrides)
    return job


class TestFileAnalysis(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.base = Path(self.tmp.name).resolve()
        (self.base / "a").mkdir()
        (self.base / "a" / "x.txt").write_bytes(b"12345")
        (self.base / "b").mkdir()
        (self.base / "b" / "y.txt").write_bytes(b"12")
        (self.base / "top.txt").write_bytes(b"1")

    def test_inventory_uses_only_regular_manifest_names(self):
        for name in ("package.json", "pnpm-lock.yaml", "package-lock.json", "README.md", ".env"):
            (self.base / name).write_text("never-return-this")
        (self.base / "go.mod").symlink_to(self.base / ".env")
        (self.base / "Cargo.toml").mkdir()
        result = analyze_files(".", base=str(self.base))
        self.assertEqual(result["project"], {"detected": ["node", "npm", "pnpm"],
            "multiple_node_lockfiles": True, "has_readme": True, "has_gitignore": False})
        self.assertNotIn("never-return-this", str(result))
        self.assertNotIn(".env", str(result))

    def test_distinct_lockfile_managers_raise_warning(self):
        for name in ("package.json", "npm-shrinkwrap.json", "yarn.lock"):
            (self.base / name).write_text("never-return-this")
        result = analyze_files(".", base=str(self.base))
        self.assertEqual(result["project"]["detected"], ["node", "npm", "yarn"])
        self.assertTrue(result["project"]["multiple_node_lockfiles"])
        self.assertNotIn("never-return-this", str(result))

    def test_bun_lockfile_formats_count_as_one_manager(self):
        for name in ("bun.lock", "bun.lockb"):
            (self.base / name).touch()
        (self.base / "yarn.lock").symlink_to(self.base / "bun.lock")
        result = analyze_files(".", base=str(self.base))
        self.assertEqual(result["project"]["detected"], ["bun"])
        self.assertFalse(result["project"]["multiple_node_lockfiles"])

    def test_counts_real_files(self):
        result = analyze_files(".", base=str(self.base))
        self.assertEqual(result["files"], 3)
        self.assertEqual(result["dirs"], 2)
        self.assertEqual(result["bytes"], 8)
        self.assertEqual(result["entries"], 3)
        self.assertFalse(result["truncated"])
        self.assertEqual(result["root"], ".")

    def test_refuses_paths_outside_the_workspace(self):
        for root in ["..", "/etc", "../.."]:
            with self.subTest(root=root):
                with self.assertRaises(PermissionError):
                    analyze_files(root, base=str(self.base))
        with self.assertRaises(FileNotFoundError):
            analyze_files("nope", base=str(self.base))

    def test_never_follows_a_symlink_out(self):
        outside = self.base.parent / ("vc-outside-" + token_hex(4))
        outside.mkdir()
        (outside / "secret.txt").write_bytes(b"hidden")
        link = self.base / "link"
        link.symlink_to(outside)
        try:
            result = analyze_files(".", base=str(self.base))
            self.assertEqual(result["files"], 3)  # the link itself is skipped
            with self.assertRaises(PermissionError):
                analyze_files("link", base=str(self.base))
        finally:
            link.unlink()
            (outside / "secret.txt").unlink()
            outside.rmdir()

    def test_inaccessible_subdirectory_marks_inventory_and_checkpoint_partial(self):
        unreadable = self.base / "unavailable"
        unreadable.mkdir()
        (unreadable / "not-counted.txt").write_bytes(b"hidden")
        real_scandir = os.scandir

        def scandir(path):
            if Path(path) == unreadable:
                raise PermissionError(errno.EACCES, "test failure", str(path))
            return real_scandir(path)

        saved = []
        with patch.object(os, "scandir", side_effect=scandir):
            result = analyze_files(".", base=str(self.base),
                                   on_checkpoint=lambda seq, data: saved.append(data))
        self.assertTrue(result["truncated"])
        self.assertTrue(saved[-1]["totals"]["truncated"])
        self.assertNotIn(str(unreadable), json.dumps(result))

    def test_unreadable_file_stat_is_not_counted_and_marks_partial(self):
        missing_stat = self.base / "transient.txt"
        missing_stat.write_bytes(b"not measured")
        nested = self.base / "subdirectory"
        nested.mkdir()
        (nested / missing_stat.name).write_bytes(b"not measured")
        before = analyze_files(".", base=str(self.base))
        real_scandir = os.scandir

        @contextmanager
        def scandir(path):
            with real_scandir(path) as entries:
                def scanned():
                    for entry in entries:
                        if entry.name == missing_stat.name:
                            proxy = Mock(wraps=entry)
                            proxy.stat.side_effect = OSError(errno.EIO, "test failure", entry.path)
                            yield proxy
                        else:
                            yield entry
                yield scanned()

        with patch.object(os, "scandir", side_effect=scandir):
            result = analyze_files(".", base=str(self.base))
        self.assertTrue(result["truncated"])
        self.assertEqual(result["files"], before["files"] - 2)
        self.assertEqual(result["bytes"], before["bytes"] - 2 * len(b"not measured"))

    def test_flat_inventory_never_counts_past_global_entry_limit(self):
        for index in range(10):
            (self.base / f"extra-{index}").write_bytes(b"x")
        with patch(f"{Worker.__module__}.MAX_ENTRIES", 3):
            result = analyze_files(".", base=str(self.base))
        self.assertTrue(result["truncated"])
        self.assertEqual(result["entries"], 3)
        self.assertEqual(result["files"] + result["dirs"], 3)

    def test_nested_inventory_shares_global_entry_limit_with_later_siblings(self):
        root = self.base / "capped"
        root.mkdir()
        nested = root / "first"
        nested.mkdir()
        (nested / "one").write_bytes(b"1")
        (nested / "two").write_bytes(b"22")
        (root / "last").write_bytes(b"12345")
        with patch(f"{Worker.__module__}.MAX_ENTRIES", 3):
            result = analyze_files("capped", base=str(self.base))
        self.assertTrue(result["truncated"])
        self.assertEqual(result["files"] + result["dirs"], 3)
        self.assertEqual(result["bytes"], 3)

    def test_skipped_nested_entries_share_the_inspection_budget(self):
        root = self.base / "inspected"
        root.mkdir()
        target = self.base / "top.txt"
        for name, count in (("a", 2), ("b", 9)):
            child = root / name
            child.mkdir()
            for index in range(count):
                (child / f"link-{index}").symlink_to(target)
        observed = []
        real_scandir = os.scandir

        @contextmanager
        def scandir(path):
            with real_scandir(path) as entries:
                def scanned():
                    for entry in entries:
                        if Path(path) in (root / "a", root / "b"):
                            observed.append(Path(path).name)
                        yield entry
                yield scanned()

        saved = []
        with patch.object(os, "scandir", side_effect=scandir), patch(
            f"{Worker.__module__}.MAX_ENTRIES", 3
        ):
            result = analyze_files("inspected", base=str(self.base),
                                   on_checkpoint=lambda seq, data: saved.append(data))
        # Two skips in a, then one in b and one lookahead to discover truncation.
        self.assertEqual(observed, ["a", "a", "b", "b"])
        self.assertTrue(result["truncated"])
        self.assertTrue(saved[-1]["totals"]["truncated"])
        self.assertEqual((result["files"], result["dirs"], result["bytes"]), (0, 2, 0))

    def test_checkpoints_allow_a_real_resume(self):
        seen = []
        analyze_files(".", base=str(self.base), on_checkpoint=lambda seq, data: seen.append((seq, data)))
        self.assertEqual([seq for seq, _ in seen], [1, 2, 3])
        first_seq, first_state = seen[0]
        self.assertEqual(first_state["next_index"], 1)
        self.assertEqual(first_state["totals"]["files"], 1)
        later = []
        resumed = analyze_files(".", base=str(self.base), resume_from=first_state,
                                start_seq=first_seq, on_checkpoint=lambda seq, data: later.append(seq))
        self.assertEqual(resumed["files"], 3)   # the count is complete, not doubled
        self.assertEqual(resumed["dirs"], 2)
        self.assertEqual(later, [2, 3])         # only the two remaining entries were walked


    def test_inventory_change_restarts_checkpoint_without_reusing_old_totals(self):
        seen = []
        analyze_files(".", base=str(self.base), on_checkpoint=lambda seq, data: seen.append((seq, data)))
        first_seq, first_state = seen[0]
        self.assertRegex(first_state["inventory_sha256"], r"^[0-9a-f]{64}$")
        (self.base / "!inserted.txt").write_bytes(b"added")
        later = []
        resumed = analyze_files(".", base=str(self.base), resume_from=first_state, start_seq=first_seq,
                                on_checkpoint=lambda seq, data: later.append((seq, data)))
        self.assertEqual(resumed, analyze_files(".", base=str(self.base)))
        self.assertEqual(later[0][0], first_seq + 1)
        self.assertEqual(later[0][1]["next_index"], 1)
        self.assertNotEqual(later[0][1]["inventory_sha256"], first_state["inventory_sha256"])

    def test_invalid_or_legacy_checkpoint_cannot_carry_totals_into_a_restart(self):
        seen = []
        expected = analyze_files(".", base=str(self.base), on_checkpoint=lambda seq, data: seen.append(data))
        state = seen[0]
        cases = [
            {"next_index": state["next_index"], "totals": state["totals"]},
            {**state, "next_index": 0},
            {**state, "next_index": 999},
            {**state, "totals": {**state["totals"], "bytes": -1}},
        ]
        for candidate in cases:
            with self.subTest(candidate=candidate):
                self.assertEqual(analyze_files(".", base=str(self.base), resume_from=candidate), expected)


class TestGenericJobs(unittest.TestCase):
    def setUp(self):
        server = self.server = HTTPServer(("127.0.0.1", 0), Handler)
        self.url = f"http://127.0.0.1:{server.server_port}"
        server.requests = []
        thread = threading.Thread(target=server.serve_forever, args=(0.02,))
        thread.start()
        self.addCleanup(server.server_close)
        self.addCleanup(thread.join)
        self.addCleanup(server.shutdown)
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.base = Path(self.tmp.name).resolve()
        (self.base / "one.txt").write_bytes(b"123")

    def test_claim_refuses_kinds_it_cannot_run(self):
        worker = Worker(self.url, "node-1", KEY)
        self.server.replies = []
        self.assertIsNone(worker.claim(["software_build", "llm_inference"]))
        self.assertEqual(self.server.requests, [])  # no request for work it cannot do

    def test_credit_worker_refuses_replayed_attempt(self):
        worker = Worker(self.url, "node-1", KEY)
        with patch.object(worker, "llm") as llm:
            job = {"kind": "llm_inference", "payload": {"model": "gpt-6.3-astra",
                   "messages": [{"role": "user", "content": "Hello"}]},
                   "attempts": 2, "max_attempts": 1}
            with self.assertRaisesRegex(Exception, "CREDIT_JOB_REQUIRES_SINGLE_ATTEMPT"):
                worker.run(job)
            llm.complete.assert_not_called()
            job["attempts"] = 1
            worker.run(job)
            llm.complete.assert_called_once()

    def test_optimization_job_reports_measured_disk_and_never_changes_state(self):
        worker = Worker(self.url, "node-1", KEY)
        job = dict(generic_job(), kind="optimization_audit", payload={"rules": ["disk_pressure"]})
        self.server.replies = [(200, {"ok": True, "job": job}),
                               (200, {"ok": True}), (200, {"ok": True})]
        with patch.dict(os.environ, {"VC_WORKSPACE": str(self.base)}):
            self.assertEqual(worker.work_once(["optimization_audit"]), "completed job-1")
        result = self.server.requests[-1][2]["result"]
        self.assertEqual(result["mode"], "read_only")
        self.assertEqual(result["changes_applied"], [])
        self.assertIn("workspace_disk_free_bytes", result["metrics"])
        self.assertEqual(result["evaluations"][0]["rule"], "disk_pressure")

    def test_optimization_job_rejects_path_override(self):
        worker = Worker(self.url, "node-1", KEY)
        with self.assertRaisesRegex(ValueError, "Invalid optimization audit payload"):
            worker.run({"kind": "optimization_audit", "payload": {"root": "/etc"}})

    def test_missing_claim_job_is_not_an_idle_worker(self):
        worker = Worker(self.url, "node-1", KEY)
        self.server.replies = [(200, {"ok": True})]
        with self.assertRaisesRegex(ProtocolError, "^Missing job field$"):
            worker.work_once(["file_analysis"])
        self.assertEqual([x[0] for x in self.server.requests], ["/api/v1/worker/claim"])

    def test_explicit_null_claim_job_keeps_worker_idle(self):
        worker = Worker(self.url, "node-1", KEY)
        self.server.replies = [(200, {"ok": True, "job": None})]
        self.assertEqual(worker.work_once(["file_analysis"]), "idle")
        self.assertEqual([x[0] for x in self.server.requests], ["/api/v1/worker/claim"])

    def test_malformed_generic_reply_reports_protocol_error_without_body(self):
        worker = Worker(self.url, "node-1", KEY)
        for raw in (b"<html>fixture marker</html>", bytes([255, 254, 1])):
            with self.subTest(raw=raw):
                self.server.replies = [(200, raw)]
                with self.assertRaisesRegex(ProtocolError, "^Invalid server JSON response$"):
                    worker.work_once(["file_analysis"])
        self.assertEqual([x[0] for x in self.server.requests], ["/api/v1/worker/claim"] * 2)

    def test_short_generic_reply_is_not_idle_even_if_json_is_valid(self):
        worker = Worker(self.url, "node-1", KEY)
        self.server.response_length_extra = 1
        self.server.replies = [(200, {"ok": True, "job": None})]
        with self.assertRaises(http.client.IncompleteRead) as raised:
            worker.work_once(["file_analysis"])
        self.assertEqual(raised.exception.partial, b"")
        self.assertEqual(raised.exception.expected, 1)
        self.server.response_length_extra = 0
        self.server.replies = [(200, {"ok": True, "job": None})]
        self.assertEqual(worker.work_once(["file_analysis"]), "idle")
        self.assertEqual([x[0] for x in self.server.requests], ["/api/v1/worker/claim"] * 2)

    def test_claim_rejects_a_bogus_job(self):
        worker = Worker(self.url, "node-1", KEY)
        for job in [dict(generic_job(), kind="shell"), dict(generic_job(), id="bad/id"),
                    dict(generic_job(), id=7)]:
            with self.subTest(job=job):
                self.server.replies = [(200, {"ok": True, "job": job})]
                with self.assertRaises(ProtocolError):
                    worker.claim(["file_analysis"])

    def test_work_once_runs_and_reports_the_real_result(self):
        worker = Worker(self.url, "node-1", KEY)
        self.server.replies = [(200, {"ok": True, "job": generic_job()}),
                               (200, {"ok": True}), (200, {"ok": True}), (200, {"ok": True})]
        with patch.dict(os.environ, {"VC_WORKSPACE": str(self.base)}):
            self.assertEqual(worker.work_once(["file_analysis"]), "completed job-1")
        paths = [request[0] for request in self.server.requests]
        self.assertEqual(paths, ["/api/v1/worker/claim", "/api/v1/jobs/job-1/events",
                                 "/api/v1/jobs/job-1/checkpoints", "/api/v1/jobs/job-1/events"])
        started, finished = self.server.requests[1][2], self.server.requests[3][2]
        self.assertEqual(started["type"], "started")
        self.assertEqual(finished["type"], "finished")
        self.assertIs(finished["ok"], True)
        self.assertEqual(finished["result"]["files"], 1)
        self.assertEqual(finished["result"]["bytes"], 3)
        checkpoint = self.server.requests[2][2]
        self.assertEqual(checkpoint["seq"], 1)
        self.assertEqual(checkpoint["data"]["next_index"], 1)

    def test_redeliver_finished_event_without_repeating_the_job(self):
        worker = Worker(self.url, "node-1", KEY)
        self.server.replies = [(200, {"ok": True, "job": generic_job()}),
                               (200, {"ok": True}), (200, {"ok": True}),
                               (503, {}), (200, {"ok": True})]
        with patch.dict(os.environ, {"VC_WORKSPACE": str(self.base)}):
            self.assertEqual(worker.work_once(["file_analysis"]), "completed job-1")
        self.assertEqual(len(self.server.requests), 5)
        self.assertEqual(self.server.requests[3], self.server.requests[4])
        self.assertEqual(self.server.requests[4][2]["result"]["bytes"], 3)

    def test_result_retry_is_bounded_and_excludes_rejections_and_starts(self):
        worker = Worker(self.url, "node-1", KEY)
        for event, status, count in (("finished", 502, 2), ("finished", 409, 1),
                                     ("finished", 401, 1), ("started", 503, 1)):
            with self.subTest(event=event, status=status):
                self.server.requests.clear()
                self.server.replies = [(status, {})] * 3
                with self.assertRaisesRegex(ProtocolError, f"HTTP {status}"):
                    worker.event("job-1", "test-event", event)
                self.assertEqual(len(self.server.requests), count)

    def test_work_once_reports_a_fatal_error_honestly(self):
        worker = Worker(self.url, "node-1", KEY)
        self.server.replies = [(200, {"ok": True, "job": generic_job(payload={"root": "missing"})}),
                               (200, {"ok": True}), (200, {"ok": True})]
        with patch.dict(os.environ, {"VC_WORKSPACE": str(self.base)}):
            self.assertEqual(worker.work_once(["file_analysis"]), "failed job-1")
        finished = self.server.requests[2][2]
        self.assertIs(finished["ok"], False)
        self.assertEqual(finished["error_class"], "fatal")
        self.assertIn("FileNotFoundError", finished["error_message"])

    def test_local_job_failure_omits_absolute_path_but_preserves_retry_class(self):
        worker = Worker(self.url, "node-1", KEY)
        private_path = str(self.base / "local-private-project")
        for kind, operation, err, error_class in (
            ("file_analysis", "analyze_files", errno.EACCES, "fatal"),
            ("optimization_audit", "audit_resources", errno.EBUSY, "transient"),
        ):
            with self.subTest(kind=kind):
                job = dict(generic_job(), kind=kind, payload={})
                self.server.requests.clear()
                self.server.replies = [(200, {"ok": True, "job": job}),
                                       (200, {"ok": True}), (200, {"ok": True})]
                with patch.dict(os.environ, {"VC_WORKSPACE": str(self.base)}), \
                     patch(f"{Worker.__module__}.{operation}",
                           side_effect=OSError(err, "local-only diagnostic", private_path)):
                    self.assertEqual(worker.work_once([kind]), "failed job-1")
                self.assertEqual(len(self.server.requests), 3)
                finished = self.server.requests[-1][2]
                self.assertIs(finished["ok"], False)
                self.assertEqual(finished["error_class"], error_class)
                self.assertNotIn(private_path, finished["error_message"])
                self.assertNotIn("local-only diagnostic", finished["error_message"])
                self.assertTrue(finished["error_message"].endswith(errno.errorcode[err]))

    def test_cli_refuses_a_kind_it_cannot_execute(self):
        server = self.server
        server.replies = []
        env = {k: v for k, v in os.environ.items() if not k.startswith("VC_")}
        env.update(VC_BASE_URL=self.url, VC_WORKER_ID="node-1", VC_WORKER_KEY=KEY,
                   VC_KINDS="software_build")
        result = subprocess.run([sys.executable, str(Path(__file__).with_name("worker.py")), "--once"],
                                env=env, timeout=10, capture_output=True, text=True)
        self.assertEqual(result.returncode, 2)
        self.assertIn("software_build", result.stderr)
        self.assertEqual(server.requests, [])


class TestIntegratedKinds(unittest.TestCase):
    """The two integrated kinds run through the real job protocol."""

    def setUp(self):
        server = self.server = HTTPServer(("127.0.0.1", 0), Handler)
        self.url = f"http://127.0.0.1:{server.server_port}"
        server.requests = []
        thread = threading.Thread(target=server.serve_forever, args=(0.02,))
        thread.start()
        self.addCleanup(server.server_close)
        self.addCleanup(thread.join)
        self.addCleanup(server.shutdown)
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name).resolve()
        (self.root / "package.json").write_text('{"name":"demo","scripts":{"test":"x"}}')

    def test_tool_run_executes_the_vendored_tool(self):
        worker = Worker(self.url, "node-1", KEY)
        job = generic_job(kind="tool_run", payload={"tool": "inventory", "project": "."})
        self.server.replies = [(200, {"ok": True, "job": job}), (200, {"ok": True}), (200, {"ok": True})]
        with patch.dict(os.environ, {"VC_WORKSPACE": str(self.root)}):
            self.assertEqual(worker.work_once(["tool_run"]), "completed job-1")
        finished = self.server.requests[2][2]
        self.assertIs(finished["ok"], True)
        self.assertEqual(finished["result"]["tool"], "inventory")
        self.assertEqual(finished["result"]["tool_version"], "1.1.0")
        self.assertEqual(finished["result"]["result"]["files"], ["package.json"])

    def test_tool_run_refuses_a_path_outside_the_workspace(self):
        worker = Worker(self.url, "node-1", KEY)
        job = generic_job(kind="tool_run", payload={"tool": "inventory", "project": "/etc"})
        self.server.replies = [(200, {"ok": True, "job": job}), (200, {"ok": True}), (200, {"ok": True})]
        with patch.dict(os.environ, {"VC_WORKSPACE": str(self.root)}):
            self.assertEqual(worker.work_once(["tool_run"]), "failed job-1")
        finished = self.server.requests[2][2]
        self.assertIs(finished["ok"], False)
        self.assertEqual(finished["error_class"], "fatal")
        self.assertIn("TOOL_OUTSIDE_WORKSPACE", finished["error_message"])

    def test_free_route_audit_reports_a_missing_gateway_honestly(self):
        worker = Worker(self.url, "node-1", KEY)
        job = generic_job(kind="free_route_audit", payload={})
        self.server.replies = [(200, {"ok": True, "job": job}), (200, {"ok": True}), (200, {"ok": True})]
        with patch.dict(os.environ, {"VC_WORKSPACE": str(self.root)}):
            os.environ.pop("FREE_ROUTE_HUNTER_BASE_URL", None)
            self.assertEqual(worker.work_once(["free_route_audit"]), "completed job-1")
        finished = self.server.requests[2][2]
        self.assertIs(finished["ok"], True)
        self.assertEqual(finished["result"]["status"], "NOT_CONFIGURED")

    def test_free_route_audit_reads_the_real_catalog(self):
        import hashlib, json as jsonlib
        payload = {"schema_version": 1, "catalog_version": "2026-12-15",
                   "policy": "STRICT_FREE_ONLY", "live_verified": False,
                   "model_discovery_endpoint": "/v1/models",
                   "inference_endpoint": "/v1/chat/completions",
                   "routes": [{"id": "openrouter-free", "kind": "llm", "label": "OpenRouter Free",
                               "capabilities": ["chat"], "configured_status": "configured",
                               "execution": "cli_only", "free_only": True, "cost": 0}]}
        canonical = jsonlib.dumps(payload, sort_keys=True, separators=(",", ":"), ensure_ascii=True)
        body = {**payload, "revision": hashlib.sha256(canonical.encode()).hexdigest()}
        gateway = HTTPServer(("127.0.0.1", 0), GatewayHandler)
        gateway.replies = [body]
        gateway.requests = []
        thread = threading.Thread(target=gateway.serve_forever, args=(0.02,))
        thread.start()
        self.addCleanup(gateway.server_close)
        self.addCleanup(thread.join)
        self.addCleanup(gateway.shutdown)
        worker = Worker(self.url, "node-1", KEY)
        job = generic_job(kind="free_route_audit", payload={})
        self.server.replies = [(200, {"ok": True, "job": job}), (200, {"ok": True}), (200, {"ok": True})]
        with patch.dict(os.environ, {"VC_WORKSPACE": str(self.root),
                                     "FREE_ROUTE_HUNTER_BASE_URL": f"http://127.0.0.1:{gateway.server_port}"}):
            self.assertEqual(worker.work_once(["free_route_audit"]), "completed job-1")
        result = self.server.requests[2][2]["result"]
        self.assertEqual(result["status"], "OK")
        self.assertEqual(result["route_count"], 1)
        self.assertEqual(result["routes_by_kind"], {"llm": 1})
        self.assertEqual(gateway.requests, ["/v1/capabilities"])


class GatewayHandler(BaseHTTPRequestHandler):
    def log_message(self, *args):
        pass

    def do_GET(self):
        self.server.requests.append(self.path)
        body = json.dumps(self.server.replies.pop(0)).encode()
        self.send_response(200)
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)
