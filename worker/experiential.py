"""Experiential gateway: free by default, explicit Astra credits route."""
import argparse
import http.client
import json
import math
import os
import re
import sys
import time
from urllib.parse import urlsplit

if __package__:
    from .route_metrics import RouteMetrics
else:
    from route_metrics import RouteMetrics

BASE_URL = "https://api.experientiallabs.ai/v1"
HOST = urlsplit(BASE_URL).hostname
CREDIT_MODEL = "gpt-6.3-astra"
CREDIT_ROUTES_PATH = "/api/models/" + CREDIT_MODEL + "/providers"
PREFERRED = CREDIT_MODEL + ":free"
PRICE_FIELDS = ("input", "output", "cached_input", "cache_write")
MAX_RESPONSE = 1024 * 1024


class GatewayError(Exception):
    """Only locally generated safe error strings."""
    def __init__(self, code, status=0, retry_after=None):
        super().__init__(code)
        self.code = code
        self.status = status
        value = retry_after.strip() if isinstance(retry_after, str) else ""
        self.retry_after = (min(int(value), 86400) if value.isascii() and
                            value.isdigit() and len(value) <= 9 else 0)


def free_model(row):
    if not isinstance(row, dict):
        return False
    model = row.get("id")
    pricing = row.get("pricing")
    return (isinstance(model, str)
            and re.fullmatch(r"[A-Za-z0-9._/-]{1,120}:free", model) is not None
            and isinstance(pricing, dict)
            and all(type(pricing.get(k + "_nano_usd_per_million_tokens")) is int
                    and pricing[k + "_nano_usd_per_million_tokens"] == 0
                    for k in PRICE_FIELDS))


def configured_models():
    raw = os.environ.get("VC_EXPLABS_MODELS", PREFERRED + ",gpt-6-luna:free")
    models = list(dict.fromkeys(x.strip() for x in raw.split(",") if x.strip()))
    if not 1 <= len(models) <= 8 or any(
            not re.fullmatch(r"[A-Za-z0-9._/-]{1,120}:free", m) for m in models):
        raise GatewayError("FREE_ONLY_MODEL_CONFIGURATION_REQUIRED")
    return models


def get_key():
    key = os.environ.get("EXPLABS_API_KEY", "")
    if not re.fullmatch(r"[!-~]{16,512}", key):
        raise GatewayError("EXPLABS_KEY_NOT_CONFIGURED")
    return key


class ExperientialGateway:
    def __init__(self):
        self.key = get_key()
        self.models = configured_models()
        self.cooldown = {}
        self.backoff = {}
        self.catalog = {}
        self.catalog_until = 0
        self.halted = False
        self.allow_credits = os.environ.get("VC_EXPLABS_ALLOW_CREDITS") == "1"
        self.adaptive_free = os.environ.get("VC_EXPLABS_ADAPTIVE_FREE") == "1"
        self.route_metrics = RouteMetrics()

    def request(self, method, path, body=None, stream=False, on_delta=None):
        # Fixed origin, default verified TLS, no redirect or proxy handling.
        if path not in ("/v1/models", "/api/v1/credits", "/v1/chat/completions", CREDIT_ROUTES_PATH):
            raise GatewayError("INVALID_GATEWAY_PATH")
        conn = http.client.HTTPSConnection(HOST, timeout=12)
        headers = {"Authorization": "Bearer " + self.key,
                   "Content-Type": "application/json",
                   "Accept": "text/event-stream" if stream else "application/json"}
        emitted = False
        deadline = time.monotonic() + 40
        try:
            conn.request(method, path, None if body is None else json.dumps(body).encode(), headers)
            reply = conn.getresponse()
            if not 200 <= reply.status < 300:
                raise GatewayError("EXPLABS_HTTP_" + str(reply.status), reply.status,
                                   reply.getheader("Retry-After"))
            if stream:
                if "text/event-stream" not in reply.getheader("Content-Type", "").lower():
                    raise GatewayError("EXPLABS_INVALID_STREAM")
                content, calls, finish, usage = [], {}, None, None
                provider = None
                total = 0
                done = False
                event = []
                while time.monotonic() < deadline:
                    line = reply.readline(65537)
                    total += len(line)
                    if len(line) > 65536 or total > MAX_RESPONSE:
                        raise GatewayError("EXPLABS_STREAM_TOO_LARGE")
                    if not line:
                        break
                    line = line.rstrip(b"\r\n")
                    if line.startswith(b"data:"):
                        event.append(line[5:].lstrip(b" "))
                        continue
                    if line or not event:
                        continue
                    data = b"\n".join(event)
                    event.clear()
                    if data == b"[DONE]":
                        done = True
                        break
                    chunk = json.loads(data)
                    if not isinstance(chunk, dict) or "error" in chunk:
                        raise GatewayError("EXPLABS_STREAM_ERROR")
                    if isinstance(chunk.get("provider"), str):
                        provider = chunk["provider"]
                    if isinstance(chunk.get("usage"), dict):
                        usage = chunk["usage"]
                    for choice in chunk.get("choices", []):
                        if choice.get("index", 0) != 0:
                            continue
                        delta = choice.get("delta") or {}
                        if choice.get("finish_reason"):
                            finish = choice["finish_reason"]
                        if isinstance(delta.get("content"), str):
                            content.append(delta["content"])
                        for tool in delta.get("tool_calls", []):
                            i = tool["index"]
                            if type(i) is not int or not 0 <= i < 16:
                                raise GatewayError("EXPLABS_INVALID_TOOL_DELTA")
                            item = calls.setdefault(i, {"id": "", "type": "function",
                                "function": {"name": "", "arguments": ""}})
                            item["id"] += tool.get("id") or ""
                            for field in ("name", "arguments"):
                                item["function"][field] += (tool.get("function") or {}).get(field) or ""
                        if delta:
                            emitted = True
                            if on_delta is not None:
                                on_delta(delta)
                if not done or not finish:
                    raise GatewayError("EXPLABS_INCOMPLETE_STREAM")
                return {"choices": [{"message": {"content": "".join(content),
                         "tool_calls": [calls[i] for i in sorted(calls)]},
                         "finish_reason": finish}], "usage": usage, "provider": provider}
            raw = reply.read(MAX_RESPONSE + 1)
            if len(raw) > MAX_RESPONSE:
                raise GatewayError("EXPLABS_RESPONSE_TOO_LARGE")
            data = json.loads(raw)
            if not isinstance(data, dict) or "error" in data:
                raise GatewayError("EXPLABS_INVALID_RESPONSE")
            return data
        except GatewayError:
            if emitted:
                raise GatewayError("EXPLABS_PARTIAL_STREAM_NO_RETRY") from None
            raise
        except (OSError, http.client.HTTPException, ValueError, TypeError, KeyError, AttributeError):
            raise GatewayError("EXPLABS_PARTIAL_STREAM_NO_RETRY" if emitted
                               else "EXPLABS_TRANSPORT_OR_PROTOCOL_ERROR") from None
        finally:
            conn.close()

    def discover(self, refresh=False):
        if refresh or time.monotonic() >= self.catalog_until:
            data = self.request("GET", "/v1/models").get("data")
            if not isinstance(data, list):
                raise GatewayError("EXPLABS_INVALID_CATALOG")
            self.catalog = {r["id"]: r for r in data if free_model(r)}
            self.catalog_until = time.monotonic() + 60
        return self.catalog

    def health(self):
        catalog = self.discover(refresh=True)
        credits = self.request("GET", "/api/v1/credits").get("data", {})
        plan = credits.get("plan") if isinstance(credits, dict) else None
        # Quota fields only; never return the entire account response.
        quota = {}
        if isinstance(plan, dict):
            for name in ("free_core", "allowance"):
                item = plan.get(name)
                today = item.get("today") if isinstance(item, dict) else None
                if isinstance(today, dict):
                    quota[name] = {k: v for k, v in today.items()
                                   if k in ("remaining_tokens", "limit_tokens", "used_tokens",
                                            "remaining_credits", "limit_credits", "used_credits",
                                            "resets_at") and isinstance(v, (int, float, str))}
        return {"provider": "experiential", "catalog_verified": True,
                "free_models": sorted(catalog), "eligible_chat_models":
                [m for m in self.models if m in catalog],
                "quota": quota, "inference_verified": False,
                "adaptive_free_enabled": self.adaptive_free,
                "local_route_metrics": self.route_metrics.snapshot(),
                "metrics_scope": "this_process_only"}

    def credit_route(self):
        """Read the account's active platform deployment; never choose BYOK."""
        rows = self.request("GET", CREDIT_ROUTES_PATH).get("providers")
        if not isinstance(rows, list):
            raise GatewayError("EXPLABS_INVALID_CREDIT_ROUTES")
        for row in rows:
            if (isinstance(row, dict) and row.get("provider") == "experiential_cloud"
                    and isinstance(row.get("id"), str) and not row["id"].startswith("byok:")
                    and all(k in row and row[k] is None for k in
                            ("provider_connection_id", "connection_alias", "base_url", "owning_org_id"))
                    and isinstance(row.get("route_id"), str) and row["route_id"]):
                return row["route_id"]
        raise GatewayError("NO_ACTIVE_PLATFORM_CREDIT_ROUTE")

    def complete(self, messages, model=None, stream=False, tools=None, on_delta=None, max_tokens=1024):
        if self.halted:
            raise GatewayError("EXPLABS_BUDGET_CIRCUIT_OPEN")
        if (not isinstance(messages, list) or not 1 <= len(messages) <= 32
                or len(json.dumps(messages).encode()) > 12000):
            raise GatewayError("INVALID_MESSAGES")
        for msg in messages:
            if (not isinstance(msg, dict) or msg.get("role") not in
                    ("system", "user", "assistant", "tool")):
                raise GatewayError("INVALID_MESSAGES")
        if type(stream) is not bool:
            raise GatewayError("INVALID_STREAM_FLAG")
        if tools is not None and (not isinstance(tools, list) or not 1 <= len(tools) <= 8
                or len(json.dumps(tools).encode()) > 6000):
            raise GatewayError("INVALID_TOOL_SCHEMA")
        if type(max_tokens) is not int or not 1 <= max_tokens <= 1024:
            raise GatewayError("INVALID_OUTPUT_CAP")
        credits = model == CREDIT_MODEL and self.allow_credits
        if model is not None and model not in self.models and not credits:
            raise GatewayError("MODEL_NOT_IN_FREE_ALLOWLIST")
        credit_pin = None
        if credits:
            models = self.request("GET", "/v1/models").get("data")
            if not isinstance(models, list) or not any(
                    isinstance(row, dict) and row.get("id") == CREDIT_MODEL for row in models):
                raise GatewayError("ASTRA_CREDIT_MODEL_NOT_AVAILABLE")
            credit_pin = self.credit_route()
            candidates = [CREDIT_MODEL]
        else:
            catalog = self.discover()
            order = ([model] if model else []) + [m for m in self.models if m != model]
            candidates = [m for m in order if m in catalog and
                          self.cooldown.get(m, 0) <= time.monotonic() and
                          (tools is None or catalog[m].get("supports_tools") is True)]
            # Explicit model requests retain their original preference.
            # Only already eligible, zero-price candidates may be reordered.
            if self.adaptive_free and model is None:
                candidates = self.route_metrics.rank(candidates, stream, tools is not None)
        if not candidates:
            raise GatewayError("NO_VERIFIED_FREE_ROUTE")
        last = None
        for attempt, route in enumerate(candidates[:2], start=1):
            body = {"model": route, "messages": messages, "max_tokens": max_tokens}
            if credits:
                body["gateway"] = {
                    "retry": {"max_attempts_per_route": 1, "max_total_attempts": 1},
                    "routing": {"route_id": credit_pin, "allow_fallbacks": False},
                }
            if stream:
                body["stream"] = True
                body["stream_options"] = {"include_usage": True}
            if tools is not None:
                body["tools"] = tools
            started = time.monotonic()
            try:
                reply = self.request("POST", "/v1/chat/completions", body, stream, on_delta)
            except GatewayError as error:
                self.route_metrics.record(route, stream, tools is not None,
                                          time.monotonic() - started, False)
                last = error
                if credits:
                    raise  # no retries or free/paid model substitutions on this lane
                if error.status in (402, 401, 403):
                    # Account/billing/auth failure: stop rather than hunt for a bypass.
                    self.cooldown[route] = time.monotonic() + 900
                    raise
                if error.status not in (429, 500, 502, 503, 504):
                    raise
                minimum = 900 if error.status == 429 else 60
                delay = min(1800, max(minimum, self.backoff.get(route, 0) * 2))
                self.backoff[route] = delay
                self.cooldown[route] = time.monotonic() + max(delay, error.retry_after)
                continue
            try:
                choice = reply["choices"][0]
                message = choice["message"]
                if not isinstance(message, dict):
                    raise TypeError
                text = message.get("content")
                calls = message.get("tool_calls") or []
                if not isinstance(calls, list) or (not isinstance(text, str) and not calls):
                    raise TypeError
            except (KeyError, IndexError, TypeError, AttributeError):
                self.route_metrics.record(route, stream, tools is not None,
                                          time.monotonic() - started, False)
                raise GatewayError("EXPLABS_INVALID_COMPLETION") from None
            usage = reply.get("usage")
            cost = usage.get("cost") if isinstance(usage, dict) else None
            if (not isinstance(usage, dict) or type(cost) not in (int, float)
                    or not math.isfinite(cost) or cost < 0):
                self.halted = True
                self.route_metrics.record(route, stream, tools is not None,
                                          time.monotonic() - started, False)
                raise GatewayError("EXPLABS_COST_UNVERIFIED")
            if credits and usage.get("is_byok") is not False:
                self.halted = True
                self.route_metrics.record(route, stream, tools is not None,
                                          time.monotonic() - started, False)
                raise GatewayError("PLATFORM_CREDIT_USAGE_UNVERIFIED")
            if (not credits and cost != 0) or usage.get("is_byok") is True:
                self.halted = True
                self.route_metrics.record(route, stream, tools is not None,
                                          time.monotonic() - started, False)
                raise GatewayError("EXPLABS_UNEXPECTED_COST")
            # Only a validated completion can restore the normal retry interval.
            self.backoff.pop(route, None)
            self.cooldown.pop(route, None)
            elapsed = max(0.0, time.monotonic() - started)
            result = {"provider": "experiential", "model": route,
                      "performance": {"request_duration_ms": round(elapsed * 1000),
                                      "gateway_attempts": attempt,
                                      "adaptive_free_enabled": self.adaptive_free and not credits and model is None},
                      "content": text, "tool_calls": calls,
                      "finish_reason": choice.get("finish_reason"),
                      "reported_cost_usd": cost,
                      "billing_mode": "experiential_credits" if credits else "free_only",
                      "upstream_provider": reply.get("provider"),
                      "usage": {k: usage[k] for k in ("prompt_tokens", "completion_tokens", "total_tokens")
                                if isinstance(usage, dict) and type(usage.get(k)) is int}}
            if len(json.dumps(result).encode()) > 12000:
                self.route_metrics.record(route, stream, tools is not None, elapsed, False)
                raise GatewayError("EXPLABS_RESULT_TOO_LARGE")
            self.route_metrics.record(route, stream, tools is not None, elapsed, True)
            return result
        raise last or GatewayError("NO_VERIFIED_FREE_ROUTE")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--health", action="store_true")
    mode.add_argument("--probe", action="store_true")
    mode.add_argument("--stream", action="store_true")
    mode.add_argument("--credits-probe", action="store_true", help="one explicit Astra credits completion")
    args = parser.parse_args()
    try:
        gateway = ExperientialGateway()
        if args.credits_probe:
            result = gateway.complete(
                [{"role": "user", "content": "Reply with a short greeting."}],
                model=CREDIT_MODEL, max_tokens=128)
            if (not isinstance(result["content"], str) or not result["content"].strip()
                    or any(k not in result["usage"] for k in
                           ("prompt_tokens", "completion_tokens", "total_tokens"))):
                raise GatewayError("LIVE_CREDIT_ACCEPTANCE_INCOMPLETE")
        else:
            result = gateway.health() if args.health else gateway.complete(
                [{"role": "user", "content": "Hello"}], stream=args.stream,
                on_delta=(lambda d: print(json.dumps(d), flush=True)) if args.stream else None)
        print(json.dumps(result, ensure_ascii=False))
        return 0
    except GatewayError as error:
        print(str(error), file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())
