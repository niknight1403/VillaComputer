"""Contract tests for the Free Route Hunter client.

The manifest is built here exactly as the gateway builds it, so these tests
check the client against the published schema rather than against a fixture
someone made up.
"""
import hashlib
import json
import threading
import unittest
from http.server import BaseHTTPRequestHandler, HTTPServer

if __package__:
    from . import free_routes as fr
else:
    import free_routes as fr


def route(**overrides):
    row = {
        "id": "openrouter-free", "kind": "llm", "label": "OpenRouter Free",
        "capabilities": ["chat"], "configured_status": "configured",
        "execution": "cli_only", "free_only": True, "cost": 0,
    }
    row.update(overrides)
    return row


def manifest(routes=None, **overrides):
    payload = {
        "schema_version": 1,
        "catalog_version": "2026-12-15",
        "policy": "STRICT_FREE_ONLY",
        "live_verified": False,
        "model_discovery_endpoint": "/v1/models",
        "inference_endpoint": "/v1/chat/completions",
        "routes": [route()] if routes is None else routes,
    }
    payload.update(overrides)
    canonical = json.dumps(payload, sort_keys=True, separators=(",", ":"), ensure_ascii=True)
    return {**payload, "revision": hashlib.sha256(canonical.encode()).hexdigest()}


class Handler(BaseHTTPRequestHandler):
    def log_message(self, *args):
        pass

    def do_GET(self):
        self.server.requests.append((self.path, dict(self.headers)))
        status, body, extra = self.server.replies.pop(0)
        payload = body if isinstance(body, bytes) else json.dumps(body).encode()
        self.send_response(status)
        for key, value in (extra or {}).items():
            self.send_header(key, value)
        self.send_header("Content-Length", str(len(payload)))
        self.end_headers()
        self.wfile.write(payload)


class TestManifestSchema(unittest.TestCase):
    def test_accepts_the_published_manifest(self):
        data = fr.validate_manifest(manifest())
        self.assertEqual(data["policy"], "STRICT_FREE_ONLY")
        self.assertIs(data["live_verified"], False)

    def test_rejects_a_non_free_route(self):
        for overrides in ({"free_only": False}, {"cost": 0.5}, {"cost": True}):
            with self.subTest(overrides=overrides):
                with self.assertRaises(fr.ManifestError):
                    fr.validate_manifest(manifest([route(**overrides)]))

    def test_rejects_a_manifest_that_is_not_strict_free_only(self):
        for overrides in ({"policy": "FREE_PREFERRED"}, {"live_verified": True},
                          {"schema_version": 2}, {"inference_endpoint": "/v1/other"},
                          {"model_discovery_endpoint": "/v1/other"}):
            with self.subTest(overrides=overrides):
                with self.assertRaises(fr.ManifestError):
                    fr.validate_manifest(manifest(**overrides))

    def test_rejects_tampered_or_duplicated_content(self):
        broken = manifest()
        broken["revision"] = "0" * 64
        with self.assertRaises(fr.ManifestError):
            fr.validate_manifest(broken)
        with self.assertRaises(fr.ManifestError):
            fr.validate_manifest(manifest([route(), route()]))
        with self.assertRaises(fr.ManifestError):
            fr.validate_manifest(manifest([route(kind="shell")]))
        with self.assertRaises(fr.ManifestError):
            fr.validate_manifest({**manifest(), "extra": 1})


class TestBaseUrl(unittest.TestCase):
    def test_requires_https_outside_loopback(self):
        for url in ("http://example.org", "ftp://example.org", "https://x/path",
                    "https://user:pass@example.org", "https://x?v=1", "https://x#f", "http://"):
            with self.subTest(url=url):
                with self.assertRaises(ValueError):
                    fr.parse_base(url, "k" * 32)

    def test_accepts_loopback_without_a_key(self):
        for url in ("http://127.0.0.1:8000", "http://localhost:8000/v1/", "https://gw.example.org"):
            with self.subTest(url=url):
                endpoint, _ = fr.parse_base(url, "k" * 32)
                self.assertTrue(endpoint.endswith("/v1/capabilities"))

    def test_requires_a_key_on_a_public_host(self):
        with self.assertRaises(ValueError):
            fr.parse_base("https://gw.example.org", "")


class TestFetching(unittest.TestCase):
    def setUp(self):
        server = self.server = HTTPServer(("127.0.0.1", 0), Handler)
        self.url = f"http://127.0.0.1:{server.server_port}"
        server.requests = []
        thread = threading.Thread(target=server.serve_forever, args=(0.02,))
        thread.start()
        self.addCleanup(server.server_close)
        self.addCleanup(thread.join)
        self.addCleanup(server.shutdown)

    def test_fetches_and_sends_the_free_only_header(self):
        self.server.replies = [(200, manifest(), None)]
        data = fr.fetch_manifest(self.url, "secret-key")
        self.assertEqual(data["catalog_version"], "2026-12-15")
        path, headers = self.server.requests[0]
        self.assertEqual(path, "/v1/capabilities")
        self.assertEqual(headers.get("X-Route-Hunter-Free-Only"), "1")
        self.assertEqual(headers.get("Authorization"), "Bearer secret-key")

    def test_maps_every_http_failure_to_its_own_status(self):
        cases = [(401, fr.UNAUTHORIZED), (403, fr.UNAUTHORIZED), (429, fr.RATE_LIMITED),
                 (500, fr.GATEWAY_ERROR), (503, fr.GATEWAY_ERROR), (400, fr.INVALID_CONFIG),
                 (404, fr.INVALID_CONFIG)]
        for code, expected in cases:
            with self.subTest(code=code):
                self.server.replies = [(code, {"error": "nope"}, None)]
                with self.assertRaises(fr.GatewayError) as caught:
                    fr.fetch_manifest(self.url, "k")
                self.assertEqual(caught.exception.status, expected)
                self.assertEqual(caught.exception.http_status, code)
                self.assertNotIn("nope", str(caught.exception))

    def test_does_not_follow_a_redirect(self):
        self.server.replies = [(302, {}, {"Location": "/elsewhere"})]
        with self.assertRaises(fr.GatewayError) as caught:
            fr.fetch_manifest(self.url, "k")
        self.assertEqual(caught.exception.http_status, 302)
        self.assertEqual(len(self.server.requests), 1)

    def test_rejects_oversized_or_non_json_answers(self):
        self.server.replies = [(200, b"{" + b" " * (fr.MAX_BYTES + 10) + b"}", None)]
        with self.assertRaises(fr.ManifestError):
            fr.fetch_manifest(self.url, "k")
        self.server.replies = [(200, b"not json", None)]
        with self.assertRaises(fr.ManifestError):
            fr.fetch_manifest(self.url, "k")


class TestAudit(unittest.TestCase):
    def test_reports_not_configured_without_an_endpoint(self):
        self.assertEqual(fr.audit()["status"], fr.NOT_CONFIGURED)

    def test_reports_an_invalid_configuration(self):
        self.assertEqual(fr.audit("http://example.org", "k")["status"], fr.INVALID_CONFIG)

    def test_reports_the_real_catalog(self):
        server = HTTPServer(("127.0.0.1", 0), Handler)
        server.requests = []
        thread = threading.Thread(target=server.serve_forever, args=(0.02,))
        thread.start()
        self.addCleanup(server.server_close)
        self.addCleanup(thread.join)
        self.addCleanup(server.shutdown)
        routes = [route(), route(id="crossref", kind="api", label="Crossref"),
                  route(id="tools", kind="mcp", label="Tool gateway")]
        server.replies = [(200, manifest(routes), None)]
        report = fr.audit(f"http://127.0.0.1:{server.server_port}", "")
        self.assertEqual(report["status"], fr.OK)
        self.assertEqual(report["route_count"], 3)
        self.assertEqual(report["routes_by_kind"], {"llm": 1, "api": 1, "mcp": 1})
        self.assertEqual(report["revision"], manifest(routes)["revision"])
        self.assertIs(report["live_verified"], False)

    def test_reports_an_unreachable_gateway(self):
        self.assertEqual(fr.audit("http://127.0.0.1:9", "k")["status"], fr.UNREACHABLE)


if __name__ == "__main__":
    unittest.main()
