"""Unit tests of the free-only policy, not evidence of live provider access."""
import io
import os
import unittest
from unittest.mock import patch, Mock

if __package__:
    from .experiential import ExperientialGateway, GatewayError, free_model, PRICE_FIELDS
else:
    from experiential import ExperientialGateway, GatewayError, free_model, PRICE_FIELDS

KEY = "test-only-" + "x" * 24
ASTRA = "gpt-6.3-astra:free"
LUNA = "gpt-6-luna:free"


def row(model=ASTRA, **prices):
    p = {k + "_nano_usd_per_million_tokens": 0 for k in PRICE_FIELDS}
    p.update(prices)
    return {"id": model, "pricing": p, "supports_tools": True}


class GatewayTests(unittest.TestCase):
    def setUp(self):
        env = patch.dict(os.environ, {"EXPLABS_API_KEY": KEY,
                                      "VC_EXPLABS_MODELS": ASTRA + "," + LUNA})
        env.start()
        self.addCleanup(env.stop)
        self.gw = ExperientialGateway()
        self.gw.allow_credits = False
        self.gw.adaptive_free = False
        self.msg = [{"role": "user", "content": "Hello"}]
        self.reply = {"choices": [{"message": {"content": "Hi"}, "finish_reason": "stop"}],
                      "usage": {"cost": 0, "total_tokens": 2}}

    def test_credit_lane_is_explicit_and_never_falls_back(self):
        self.gw.allow_credits = True
        platform = {"id": "public", "provider": "experiential_cloud",
                    "provider_connection_id": None, "connection_alias": None,
                    "base_url": None, "owning_org_id": None, "route_id": "platform-test"}
        byok = dict(platform, id="byok:private", route_id="private-test")
        reply = dict(self.reply, provider="experiential_cloud",
                     usage={"cost": 0.001, "is_byok": False, "total_tokens": 2})
        tool = {"type": "function", "function": {"name": "lookup", "parameters": {"type": "object"}}}
        with patch.object(self.gw, "request", side_effect=[
                {"data": [{"id": "gpt-6.3-astra"}]},
                {"providers": [byok, platform]}, reply]) as req:
            result = self.gw.complete(self.msg, "gpt-6.3-astra", stream=True, tools=[tool])
            body = req.call_args.args[2]
            self.assertEqual(body["model"], "gpt-6.3-astra")
            self.assertEqual(body["tools"], [tool])
            self.assertEqual(body["stream_options"], {"include_usage": True})
            self.assertEqual(body["gateway"]["routing"],
                             {"route_id": "platform-test", "allow_fallbacks": False})
            self.assertEqual(body["gateway"]["retry"]["max_total_attempts"], 1)
            self.assertEqual(result["reported_cost_usd"], 0.001)
            self.assertEqual(result["billing_mode"], "experiential_credits")
        with patch.object(self.gw, "request", side_effect=[
                {"data": [{"id": "gpt-6.3-astra"}]},
                {"providers": [platform]}, GatewayError("rate", 429)]) as req:
            with self.assertRaises(GatewayError):
                self.gw.complete(self.msg, "gpt-6.3-astra")
            self.assertEqual(req.call_count, 3)

    def test_credit_route_refuses_private_provider(self):
        self.gw.allow_credits = True
        with patch.object(self.gw, "request", side_effect=[
                {"data": [{"id": "gpt-6.3-astra"}]},
                {"providers": [{"id": "byok:key", "provider": "experiential_cloud",
                                "route_id": "private"}]}]) as req:
            with self.assertRaisesRegex(GatewayError, "NO_ACTIVE_PLATFORM_CREDIT_ROUTE"):
                self.gw.complete(self.msg, "gpt-6.3-astra")
            self.assertEqual(req.call_count, 2)

    def test_strict_prices(self):
        self.assertTrue(free_model(row()))
        self.assertFalse(free_model(row("gpt-6.3-astra")))
        for value in (None, 1, "0", False):
            self.assertFalse(free_model(row(input_nano_usd_per_million_tokens=value)))

    def test_paid_route_rejected_without_network(self):
        with patch.object(self.gw, "request") as req:
            with self.assertRaisesRegex(GatewayError, "MODEL_NOT_IN_FREE_ALLOWLIST"):
                self.gw.complete(self.msg, "gpt-6.3-astra")
            req.assert_not_called()

    def test_free_route_backoff_and_recovery(self):
        with patch.object(self.gw, "discover", return_value={ASTRA: row()}), \
                patch("time.monotonic") as clock, patch.object(self.gw, "request", side_effect=[
                    GatewayError("busy", 503, "100"), GatewayError("busy", 503),
                    self.reply, GatewayError("rate", 429, "1200")]) as request:
            for now, until in [(0, 100), (100, 220)]:
                clock.return_value = now
                with self.assertRaises(GatewayError):
                    self.gw.complete(self.msg)
                self.assertEqual(self.gw.cooldown[ASTRA], until)
                clock.return_value = until - 1
                with self.assertRaisesRegex(GatewayError, "NO_VERIFIED_FREE_ROUTE"):
                    self.gw.complete(self.msg)
            clock.return_value = 220
            self.assertEqual(self.gw.complete(self.msg)["content"], "Hi")
            self.assertFalse(self.gw.backoff)
            with self.assertRaises(GatewayError):
                self.gw.complete(self.msg)
            self.assertEqual(self.gw.cooldown[ASTRA], 1420)
            self.assertEqual(request.call_count, 4)

    def test_retry_after_is_bounded(self):
        for raw in ("-1", "nan", "1.5", "1" * 5000, None):
            self.assertEqual(GatewayError("busy", 503, raw).retry_after, 0)
        self.assertEqual(GatewayError("busy", 503, "999999").retry_after, 86400)

    def test_discovery_only_and_free_fallback(self):
        with patch.object(self.gw, "request", side_effect=[
                {"data": [row(), row(LUNA), row("paid")]},
                GatewayError("rate", 429), self.reply, self.reply]) as req:
            self.assertEqual(self.gw.complete(self.msg)["model"], LUNA)
            self.assertEqual(self.gw.complete(self.msg)["model"], LUNA)
            models = [c.args[2]["model"] for c in req.call_args_list if c.args[0] == "POST"]
            self.assertEqual(models, [ASTRA, LUNA, LUNA])

    def test_adaptive_routing_preserves_explicit_preference(self):
        self.gw.adaptive_free = True
        for _ in range(3):
            self.gw.route_metrics.record(ASTRA, False, False, 2.0, True)
            self.gw.route_metrics.record(LUNA, False, False, 0.1, True)
        with patch.object(self.gw, "request", side_effect=[
                {"data": [row(), row(LUNA), row("paid")]}, self.reply, self.reply]) as req:
            result = self.gw.complete(self.msg)
            self.assertEqual(result["model"], LUNA)
            self.assertGreaterEqual(result["performance"]["request_duration_ms"], 0)
            self.assertEqual(result["performance"]["gateway_attempts"], 1)
            self.assertEqual(self.gw.complete(self.msg, model=ASTRA)["model"], ASTRA)
            self.assertEqual([x.args[2]["model"] for x in req.call_args_list if x.args[0]=="POST"],
                             [LUNA, ASTRA])

    def test_adaptive_routing_never_bypasses_eligibility(self):
        self.gw.adaptive_free = True
        for _ in range(3):
            self.gw.route_metrics.record(ASTRA, False, True, 2.0, True)
            self.gw.route_metrics.record(LUNA, False, True, 0.1, True)
        no_tools = dict(row(LUNA), supports_tools=False)
        tool = {"type":"function","function":{"name":"lookup","parameters":{"type":"object"}}}
        with patch.object(self.gw, "request", side_effect=[
                {"data": [row(), no_tools]}, self.reply]) as req:
            self.assertEqual(self.gw.complete(self.msg, tools=[tool])["model"], ASTRA)
            self.assertEqual(req.call_count, 2)

    def test_attempt_observations_do_not_require_extra_requests(self):
        with patch.object(self.gw, "request", side_effect=[
                {"data": [row(), row(LUNA)]}, GatewayError("rate",429), self.reply]) as req:
            result = self.gw.complete(self.msg)
            self.assertEqual(result["performance"]["gateway_attempts"], 2)
            observed = {x["model"]: x for x in self.gw.route_metrics.snapshot()}
            self.assertEqual(observed[ASTRA]["failures"], 1)
            self.assertEqual(observed[LUNA]["successes"], 1)
            self.assertEqual(req.call_count, 3)

    def test_missing_prices_fail_closed(self):
        with patch.object(self.gw, "request", return_value={"data": [{"id": ASTRA}]}) as req:
            with self.assertRaisesRegex(GatewayError, "NO_VERIFIED_FREE_ROUTE"):
                self.gw.complete(self.msg)
            self.assertEqual(req.call_count, 1)

    def test_payment_error_no_fallback(self):
        with patch.object(self.gw, "request", side_effect=[
                {"data": [row(), row(LUNA)]}, GatewayError("payment", 402)]) as req:
            with self.assertRaises(GatewayError):
                self.gw.complete(self.msg)
            self.assertEqual(req.call_count, 2)

    def test_cost_circuit(self):
        reply = dict(self.reply, usage={"cost": 1})
        with patch.object(self.gw, "request", side_effect=[{"data": [row()]}, reply]):
            with self.assertRaisesRegex(GatewayError, "EXPLABS_UNEXPECTED_COST"):
                self.gw.complete(self.msg)
            with self.assertRaisesRegex(GatewayError, "BUDGET_CIRCUIT"):
                self.gw.complete(self.msg)

    def test_stream_and_tool_delta_assembly(self):
        response = Mock(status=200)
        response.getheader.return_value = "text/event-stream"
        response.readline = io.BytesIO(
            b'data: {"choices":[{"index":0,"delta":{"content":"Hi"}}]}\n\n'
            b'data: {"choices":[{"index":0,"delta":{"tool_calls":[{"index":0,"id":"call1","function":{"name":"lookup","arguments":"{}"}}]}}]}\n\n'
            b'data: {"choices":[{"index":0,"delta":{},"finish_reason":"tool_calls"}],"usage":{"cost":0}}\n\n'
            b'data: [DONE]\n\n').readline
        deltas = []
        with patch("http.client.HTTPSConnection") as conn:
            conn.return_value.getresponse.return_value = response
            result = self.gw.request("POST", "/v1/chat/completions",
                                     {"model": ASTRA}, True, deltas.append)
            conn.assert_called_once_with("api.experientiallabs.ai", timeout=12)
        self.assertEqual(len(deltas), 2)
        self.assertEqual(result["choices"][0]["message"]["content"], "Hi")
        self.assertEqual(result["choices"][0]["message"]["tool_calls"][0]["function"]["name"], "lookup")

    def test_stream_requests_usage(self):
        with patch.object(self.gw, "request", side_effect=[{"data": [row()]}, self.reply]) as req:
            result = self.gw.complete(self.msg, stream=True)
            self.assertEqual(result["reported_cost_usd"], 0)
            body = req.call_args.args[2]
            self.assertIs(body["stream"], True)
            self.assertEqual(body["stream_options"], {"include_usage": True})

    def test_missing_cost_fails_closed(self):
        reply = dict(self.reply, usage={"total_tokens": 2})
        with patch.object(self.gw, "request", side_effect=[{"data": [row()]}, reply]):
            with self.assertRaisesRegex(GatewayError, "EXPLABS_COST_UNVERIFIED"):
                self.gw.complete(self.msg)
            with self.assertRaisesRegex(GatewayError, "BUDGET_CIRCUIT"):
                self.gw.complete(self.msg)

    def test_byok_rejected(self):
        reply = dict(self.reply, usage={"cost": 0, "is_byok": True})
        with patch.object(self.gw, "request", side_effect=[{"data": [row()]}, reply]):
            with self.assertRaisesRegex(GatewayError, "EXPLABS_UNEXPECTED_COST"):
                self.gw.complete(self.msg)

    def test_incomplete_stream_not_success(self):
        response = Mock(status=200)
        response.getheader.return_value = "text/event-stream"
        response.readline = io.BytesIO(
            b'data: {"choices":[{"index":0,"delta":{"content":"Hi"}}]}\n\n').readline
        with patch("http.client.HTTPSConnection") as conn:
            conn.return_value.getresponse.return_value = response
            with self.assertRaisesRegex(GatewayError, "PARTIAL_STREAM_NO_RETRY"):
                self.gw.request("POST", "/v1/chat/completions", {"model": ASTRA}, True)

    def test_redirect_not_followed(self):
        with patch("http.client.HTTPSConnection") as conn:
            conn.return_value.getresponse.return_value = Mock(status=307)
            with self.assertRaisesRegex(GatewayError, "HTTP_307"):
                self.gw.request("GET", "/v1/models")
            conn.return_value.request.assert_called_once()


if __name__ == "__main__":
    unittest.main()
