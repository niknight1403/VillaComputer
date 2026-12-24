"""Loopback transport/contract tests; fixture answers are not model evidence."""
from concurrent.futures import ThreadPoolExecutor
from contextlib import contextmanager
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
import threading
import time
import unittest
from unittest.mock import patch

if __package__:
    from . import mesh_router as mr
else:
    import mesh_router as mr

DIGEST = "abc123" * 10 + "abcd"


def route(port, id="local-a", model="test:1", **changes):
    row = {"id": id, "kind": "ollama_local", "origin": f"http://127.0.0.1:{port}",
           "model": model, "digest": DIGEST, "capabilities": ["chat", "code"],
           "timeout_ms": 1000, "max_concurrency": 1, "cost_tier": "local", "trust_level": "trusted"}
    return {**row, **changes}


def task(prompt="alpha", capability="chat", **kwargs):
    return {"mode": "cascade", "capability": capability, "prompt": prompt, **kwargs}


class Handler(BaseHTTPRequestHandler):
    def log_message(self, *args):
        pass

    def reply(self, status, data, headers=None):
        raw = data if isinstance(data, bytes) else json.dumps(data).encode()
        self.send_response(status)
        for k, v in (headers or {}).items():
            self.send_header(k, v)
        self.send_header("Content-Length", str(len(raw)))
        self.end_headers()
        try:
            self.wfile.write(raw)
        except (BrokenPipeError, ConnectionResetError):
            pass

    def do_GET(self):
        server = self.server
        with server.lock:
            server.paths.append((self.path, None))
        self.reply(200, {"models": [{"name": server.model, "model": server.model,
                                    "digest": server.digest, "size": 32 * 1024 * 1024}]})

    def do_POST(self):
        server = self.server
        payload = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
        with server.lock:
            server.paths.append((self.path, payload))
            server.inflight += 1
            server.max_inflight = max(server.max_inflight, server.inflight)
        try:
            if server.barrier:
                server.barrier.wait(timeout=2)
            if server.delay:
                time.sleep(server.delay)
            if server.trickle:
                raw = b'{"done":true}'
                self.send_response(200)
                self.send_header("Content-Length", str(len(raw)))
                self.end_headers()
                try:
                    for byte in raw:
                        self.wfile.write(bytes([byte]))
                        self.wfile.flush()
                        time.sleep(0.03)
                except (BrokenPipeError, ConnectionResetError):
                    pass
            elif server.redirect:
                self.reply(302, {}, {"Location": "https://example.invalid/leak"})
            elif server.status != 200:
                self.reply(server.status, {"error": "never expose secret raw error"}, {"Retry-After": "31"})
            elif server.raw is not None:
                self.reply(200, server.raw)
            else:
                self.reply(200, {"model": payload["model"], "response": "fixture: " + payload["prompt"],
                                 "done": True, "prompt_eval_count": 4, "eval_count": 3})
        finally:
            with server.lock:
                server.inflight -= 1


@contextmanager
def endpoint(model="test:1"):
    server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    server.model, server.digest = model, DIGEST
    server.paths, server.raw, server.delay, server.redirect = [], None, 0, False
    server.status, server.lock, server.inflight, server.max_inflight = 200, threading.Lock(), 0, 0
    server.barrier = None
    server.trickle = False
    thread = threading.Thread(target=lambda: server.serve_forever(poll_interval=0.01), daemon=True)
    thread.start()
    try:
        yield server
    finally:
        server.shutdown()
        server.server_close()
        thread.join(timeout=2)


class MeshConfigTests(unittest.TestCase):
    def test_explicit_opt_in_and_pin(self):
        self.assertIsNone(mr.MeshRouter.from_env({}))
        with self.assertRaisesRegex(mr.MeshError, "INVALID_ROUTE_CONFIG"):
            mr.MeshRouter.from_env({"VC_MESH_LOCAL_ONLY": "1"})
        item = route(11434)
        router = mr.MeshRouter.from_env({"VC_MESH_LOCAL_ONLY": "1", "VC_MESH_ROUTES": json.dumps([item])})
        self.assertEqual(router.snapshot()[0]["attempts"], 0)
        for changed in ({"cost_tier": "credits"}, {"trust_level": "untrusted_quarantine"},
                        {"kind": "llm_api"}, {"digest": ""}, {"model": "model:cloud"},
                        {"model": "registry.invalid/model:1"}, {"max_concurrency": True},
                        {"capabilities": ["shell"]}, {"origin": "https://example.invalid:443"},
                        {"origin": "http://localhost:11434"}, {"origin": "http://127.0.0.1:11434/api/generate"},
                        {"origin": "http://127.0.0.1:11434?x=1"}, {"origin": "http://127.0.0.1:0"}):
            with self.subTest(changed=changed), self.assertRaises(mr.MeshError):
                mr.MeshRouter([{**item, **changed}])
        with self.assertRaisesRegex(mr.MeshError, "DUPLICATE_ROUTE"):
            mr.MeshRouter([item, {**item, "id": "second"}])

    def test_validates_entire_fanout_before_any_request(self):
        with endpoint() as s:
            router = mr.MeshRouter([route(s.server_port)])
            for payload in ({"mode": "cascade", "capability": "shell", "prompt": "alpha"},
                            task("x" * (mr.MAX_PROMPT_BYTES+1)), task(max_output_tokens=True),
                            task(model="unauthorized"), task(base_url="http://other"),
                            {"mode": "fan_out", "tasks": [{"capability": "chat", "prompt": "safe"},
                                                          {"capability": "chat", "prompt": "", "exec": "x"}]}):
                with self.assertRaises(mr.MeshError):
                    router.run(payload)
            self.assertEqual(s.paths, [])


class MeshTransportTests(unittest.TestCase):
    def test_actual_http_pin_and_constrained_generation(self):
        with endpoint() as s:
            router = mr.MeshRouter([route(s.server_port)])
            result = router.run(task(max_output_tokens=12))
            self.assertEqual(result["results"][0]["text"], "fixture: alpha")
            self.assertEqual(result["budget"]["output_tokens_reserved"], 12)
            self.assertEqual(result["routes"][0]["successes"], 1)
            self.assertEqual([p[0] for p in s.paths], ["/api/tags", "/api/generate"])
            body = s.paths[1][1]
            self.assertEqual(body["options"], {"num_predict": 12, "num_ctx": 4096})
            self.assertEqual(body["keep_alive"], 0)
            self.assertNotIn("tools", body)
            self.assertNotIn("alpha", json.dumps(router.snapshot()))

    def test_capability_filter_and_digest_mismatch_never_send_prompt(self):
        with endpoint() as a, endpoint() as b:
            a.digest = "f" * 64
            router = mr.MeshRouter([route(a.server_port), route(b.server_port, id="local-b", capabilities=["review"])])
            with self.assertRaisesRegex(mr.MeshError, "NO_CAPABLE_ROUTE"):
                router.run(task(capability="summarize"))
            with self.assertRaisesRegex(mr.MeshError, "ALL_ROUTES_FAILED"):
                router.run(task())
            self.assertEqual(a.paths, [("/api/tags", None)])
            self.assertEqual(b.paths, [])
            self.assertEqual(router.snapshot()[0]["last_error"], "LOCAL_MODEL_PIN_MISMATCH")

    def test_rate_limit_fallback_and_open_circuit(self):
        with endpoint() as a, endpoint() as b:
            a.status = 429
            router = mr.MeshRouter([route(a.server_port), route(b.server_port, id="local-b")])
            r = router.run(task())
            self.assertEqual(r["results"][0]["routes_attempted"], ["local-a", "local-b"])
            self.assertEqual(r["routes"][0]["circuit"], "OPEN")
            self.assertEqual(router.run(task())["results"][0]["route"], "local-b")
            self.assertEqual(len(a.paths), 2)
            self.assertGreater(router.states["local-a"].open_until, time.monotonic() + 29)

    def test_two_failures_open_and_one_halfopen_recovers(self):
        with endpoint() as a:
            a.status = 500
            router = mr.MeshRouter([route(a.server_port)])
            for _ in range(2):
                with self.assertRaisesRegex(mr.MeshError, "ALL_ROUTES_FAILED"):
                    router.run(task())
            self.assertEqual(router.snapshot()[0]["circuit"], "OPEN")
            with self.assertRaisesRegex(mr.MeshError, "CIRCUIT_OPEN"):
                router.run(task())
            self.assertEqual(len(a.paths), 4)
            router.states["local-a"].open_until = time.monotonic() - 0.1
            self.assertEqual(router.snapshot()[0]["circuit"], "HALF_OPEN")
            a.status = 200
            self.assertEqual(router.run(task())["status"], "OK")
            self.assertEqual(router.snapshot()[0]["circuit"], "CLOSED")

    def test_timeout_and_redirect_do_not_return_remote_body(self):
        with endpoint() as a, endpoint() as b:
            a.delay = 0.9
            router = mr.MeshRouter([route(a.server_port, timeout_ms=100), route(b.server_port, id="local-b")])
            before = time.monotonic()
            self.assertEqual(router.run(task())["results"][0]["route"], "local-b")
            self.assertLess(time.monotonic() - before, 0.75)
            self.assertEqual(router.snapshot()[0]["last_error"], "ROUTE_TIMEOUT")
            b.redirect = True
            with self.assertRaisesRegex(mr.MeshError, "ALL_ROUTES_FAILED"):
                router.run(task())
            self.assertEqual(router.snapshot()[1]["last_error"], "ROUTE_REFUSED")

    def test_absolute_deadline_with_trickled_body(self):
        with endpoint() as s:
            s.trickle = True
            router = mr.MeshRouter([route(s.server_port, timeout_ms=120)])
            before = time.monotonic()
            with self.assertRaisesRegex(mr.MeshError, "ALL_ROUTES_FAILED"):
                router.run(task())
            self.assertLess(time.monotonic() - before, 0.3)
            self.assertEqual(router.snapshot()[0]["last_error"], "ROUTE_TIMEOUT")

    def test_bad_json_bad_schema_and_oversize(self):
        for raw, error in ((b"broken", "INVALID_JSON"), (b'{"done":true,"done":false}', "INVALID_JSON"),
                           (b'{"model":"test:1","response":"answer","done":true,"eval_count":false,"prompt_eval_count":2}', "INVALID_COMPLETION"),
                           (b'{"model":"test:1","response":"escape\\u001b","done":true,"eval_count":3,"prompt_eval_count":2}', "INVALID_COMPLETION"),
                           (b"a" * (mr.MAX_HTTP_BYTES + 1), "RESPONSE_TOO_LARGE")):
            with self.subTest(error=error), endpoint() as s:
                s.raw = raw
                router = mr.MeshRouter([route(s.server_port)])
                with self.assertRaisesRegex(mr.MeshError, "ALL_ROUTES_FAILED"):
                    router.run(task())
                self.assertEqual(router.snapshot()[0]["last_error"], error)

    def test_budget_reserves_even_failed_attempts(self):
        with endpoint() as a, endpoint() as b:
            a.status = 500
            router = mr.MeshRouter([route(a.server_port), route(b.server_port, id="local-b")])
            with patch.object(mr, "MAX_RESERVED_TOKENS", 512):
                with self.assertRaisesRegex(mr.MeshError, "JOB_BUDGET_EXHAUSTED"):
                    router.run(task(max_output_tokens=512))
            self.assertEqual(len(a.paths), 2)
            self.assertEqual(b.paths, [])
            self.assertEqual(router.snapshot()[1]["inflight"], 0)

    def test_real_parallel_http_and_result_order(self):
        with endpoint() as s:
            s.barrier = threading.Barrier(2)
            router = mr.MeshRouter([route(s.server_port, max_concurrency=2)])
            result = router.run({"mode": "fan_out", "tasks": [{"capability": "chat", "prompt": p}
                                                            for p in ("one", "two")]})
            self.assertEqual(s.max_inflight, 2)
            self.assertEqual([r["text"] for r in result["results"]], ["fixture: one", "fixture: two"])
            self.assertEqual(result["budget"]["attempts_reserved"], 2)

    def test_route_concurrency_across_multiple_jobs(self):
        with endpoint() as s:
            s.delay = 0.05
            router = mr.MeshRouter([route(s.server_port)])
            with ThreadPoolExecutor(max_workers=3) as pool:
                results = list(pool.map(lambda p: router.run(task(prompt=p)), ("one", "two", "three")))
            self.assertEqual([r["status"] for r in results], ["OK"] * 3)
            self.assertEqual(s.max_inflight, 1)

    def test_failed_part_is_not_success(self):
        with endpoint() as s:
            router = mr.MeshRouter([route(s.server_port)])
            with self.assertRaisesRegex(mr.MeshError, "FAN_OUT_INCOMPLETE"):
                router.run({"mode": "fan_out", "tasks": [{"capability": "chat", "prompt": "one"},
                                                         {"capability": "review", "prompt": "two"}]})
            self.assertEqual(len(s.paths), 2)


if __name__ == "__main__":
    unittest.main()
