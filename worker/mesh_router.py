"""Bounded, opt-in, local-only Ollama mesh. No external transports or tools.

The configured loopback server is a trusted dependency; operators must disable
its cloud mode and deny network egress. This module never downloads models.
"""
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
import http.client
import ipaddress
import json
import os
import re
import socket
import threading
import time
from urllib.parse import urlsplit

CAPABILITIES = frozenset({"chat", "code", "review", "summarize"})
MAX_PROMPT_BYTES = 4096
MAX_OUTPUT_BYTES = 4096
MAX_OUTPUT_TOKENS = 512
MAX_HTTP_BYTES = 65536
MAX_ROUTES = 8
MAX_TASKS = 4
MAX_CALLS = 8
MAX_RESERVED_TOKENS = 2048
MAX_JOB_SECONDS = 40
GLOBAL_CONCURRENCY = 2
FAILURES_TO_OPEN = 2
COOLDOWN_SECONDS = 30
_ID = re.compile(r"[A-Za-z0-9][A-Za-z0-9_.-]{0,63}")
# Deliberately reject registry/host prefixes and implicit/latest tag selection.
_MODEL = re.compile(r"[A-Za-z0-9_][A-Za-z0-9_.-]{0,63}:[A-Za-z0-9_][A-Za-z0-9_.-]{0,63}")
_DIGEST = re.compile(r"(?:sha256:)?([a-f0-9]{64})")


# Reject likely credentials before sending even to the local daemon or returning
# its response to a remote job store. This is deliberately conservative, not a
# complete secret scanner; operators must never submit private credential text.
_SECRET = re.compile(r"(?i)(-----BEGIN [A-Z0-9 ]*PRIVATE KEY-----|\bBearer\s+[A-Za-z0-9._~+/=-]{12,}|\b(?:sk-[A-Za-z0-9_-]{16,}|gh[pousr]_[A-Za-z0-9]{20,}|AIza[A-Za-z0-9_-]{20,})\b|[a-z][a-z0-9+.-]*://[^/\s:@]+:[^/\s@]+@|\b[A-Z0-9_]*(?:API_KEY|SECRET|TOKEN|PASSWORD|PRIVATE_KEY)[A-Z0-9_]*\s*=\s*['\"]?[^\s'\"]{6,})")
def _credential_text(value):
    if _SECRET.search(value):
        return True
    for name in ('VC_WORKER_KEY','EXPLABS_API_KEY','FREE_ROUTE_HUNTER_API_KEY'):
        secret = os.environ.get(name, '')
        if len(secret) >= 8 and secret in value:
            return True
    return False

class MeshError(Exception):
    """Safe error code. Provider text, filenames and prompts are never included."""
    def __init__(self, code, retry_after=0):
        super().__init__(code)
        self.code = code
        self.retry_after = retry_after


def _pairs(pairs):
    out = {}
    for key, value in pairs:
        if key in out:
            raise ValueError("duplicate key")
        out[key] = value
    return out


def _reject_constant(_):
    raise ValueError("non-finite")


def _json(raw):
    try:
        return json.loads(raw, object_pairs_hook=_pairs, parse_constant=_reject_constant)
    except (ValueError, UnicodeError, RecursionError):
        raise MeshError("INVALID_JSON") from None


def _size(text):
    try:
        return len(text.encode("utf-8"))
    except UnicodeError:
        raise MeshError("INVALID_TEXT") from None


def _integer(value, low, high):
    return type(value) is int and low <= value <= high


def _origin(value):
    if not isinstance(value, str) or not re.fullmatch(r"http://(?:127\.0\.0\.1|\[::1\]):[0-9]{1,5}/?", value):
        raise MeshError("INVALID_LOCAL_ORIGIN")
    try:
        parts = urlsplit(value)
        if not ipaddress.ip_address(parts.hostname).is_loopback or not 1 <= parts.port <= 65535:
            raise ValueError()
    except ValueError:
        raise MeshError("INVALID_LOCAL_ORIGIN") from None
    return parts.hostname, parts.port


def _digest(value):
    match = _DIGEST.fullmatch(value) if isinstance(value, str) else None
    return match.group(1) if match else None


@dataclass(frozen=True)
class Route:
    id: str
    host: str
    port: int
    model: str
    digest: str
    capabilities: frozenset
    timeout_ms: int
    max_concurrency: int

    @classmethod
    def parse(cls, row):
        if not isinstance(row, dict) or set(row) != {
                "id", "kind", "origin", "model", "digest", "capabilities",
                "timeout_ms", "max_concurrency", "cost_tier", "trust_level"}:
            raise MeshError("INVALID_ROUTE_FIELDS")
        if row["kind"] != "ollama_local" or row["cost_tier"] != "local" or row["trust_level"] != "trusted":
            raise MeshError("ROUTE_NOT_LOCAL_TRUSTED")
        route_id, model = row["id"], row["model"]
        if not isinstance(route_id, str) or not _ID.fullmatch(route_id):
            raise MeshError("INVALID_ROUTE_ID")
        if not isinstance(model, str) or not _MODEL.fullmatch(model) or "cloud" in model.lower():
            raise MeshError("INVALID_LOCAL_MODEL")
        digest = _digest(row["digest"])
        if not digest or digest == "0" * 64:
            raise MeshError("MODEL_DIGEST_REQUIRED")
        capabilities = row["capabilities"]
        if (not isinstance(capabilities, list) or not capabilities
                or not all(isinstance(item, str) and item in CAPABILITIES for item in capabilities)
                or len(set(capabilities)) != len(capabilities)):
            raise MeshError("INVALID_CAPABILITIES")
        if not _integer(row["timeout_ms"], 100, 30000) or not _integer(row["max_concurrency"], 1, GLOBAL_CONCURRENCY):
            raise MeshError("INVALID_ROUTE_LIMITS")
        host, port = _origin(row["origin"])
        return cls(route_id, host, port, model, digest, frozenset(capabilities),
                   row["timeout_ms"], row["max_concurrency"])


class _RouteState:
    def __init__(self):
        self.failures = 0
        self.successes = 0
        self.attempts = 0
        self.latency_ms = None
        self.open_until = 0.0
        self.inflight = 0
        self.probe = False
        self.last_error = None


class _Budget:
    def __init__(self):
        self.lock = threading.Lock()
        self.deadline = time.monotonic() + MAX_JOB_SECONDS
        self.calls = 0
        self.reserved = 0

    def reserve(self, tokens):
        with self.lock:
            if time.monotonic() >= self.deadline:
                raise MeshError("JOB_DEADLINE")
            if self.calls >= MAX_CALLS or self.reserved + tokens > MAX_RESERVED_TOKENS:
                raise MeshError("JOB_BUDGET_EXHAUSTED")
            self.calls += 1
            self.reserved += tokens

    def report(self):
        return {"attempts_reserved": self.calls, "output_tokens_reserved": self.reserved,
                "max_attempts": MAX_CALLS, "max_output_tokens_reserved": MAX_RESERVED_TOKENS}


def _remaining(deadline):
    remaining = deadline - time.monotonic()
    if remaining <= 0:
        raise MeshError("ROUTE_TIMEOUT")
    return remaining


def _close_socket(sock):
    try:
        sock.shutdown(socket.SHUT_RDWR)
    except OSError:
        pass


def _http_json(route, method, path, body, deadline):
    """No redirects, proxy env, auth headers or DNS names. Absolute deadline.

    TCP shutdown is scheduled against the absolute deadline: unlike a plain
    socket timeout, slowly trickled headers/body do not extend the deadline.
    """
    conn = http.client.HTTPConnection(route.host, route.port, timeout=_remaining(deadline))
    timer = None
    try:
        conn.connect()
        sock = conn.sock
        timer = threading.Timer(_remaining(deadline), _close_socket, args=(sock,))
        timer.daemon = True
        timer.start()
        data = None if body is None else json.dumps(body, ensure_ascii=True, separators=(",", ":")).encode("ascii")
        conn.request(method, path, body=data,
                     headers={"Content-Type": "application/json", "Accept": "application/json",
                              "Accept-Encoding": "identity", "Connection": "close"})
        with conn.getresponse() as response:
            if response.status == 429:
                raw_retry = response.getheader("Retry-After", "")
                retry = min(int(raw_retry), 300) if re.fullmatch(r"[0-9]{1,5}", raw_retry) else COOLDOWN_SECONDS
                raise MeshError("RATE_LIMITED", max(COOLDOWN_SECONDS, retry))
            if response.status != 200:
                raise MeshError("HTTP_ERROR" if response.status >= 500 else "ROUTE_REFUSED")
            if response.getheader("Content-Encoding", "identity").lower() != "identity":
                raise MeshError("ENCODING_REFUSED")
            if response.length is not None and response.length > MAX_HTTP_BYTES:
                raise MeshError("RESPONSE_TOO_LARGE")
            raw = response.read(MAX_HTTP_BYTES + 1)
            _remaining(deadline)
            if len(raw) > MAX_HTTP_BYTES:
                raise MeshError("RESPONSE_TOO_LARGE")
            if response.length:
                raise MeshError("INCOMPLETE_RESPONSE")
        _remaining(deadline)
        return _json(raw)
    except TimeoutError:
        raise MeshError("ROUTE_TIMEOUT") from None
    except (OSError, http.client.HTTPException):
        raise MeshError("ROUTE_TIMEOUT" if time.monotonic() >= deadline else "ROUTE_UNREACHABLE") from None
    finally:
        if timer is not None:
            timer.cancel()
        conn.close()


def _pinned_model(route, deadline):
    catalog = _http_json(route, "GET", "/api/tags", None, deadline)
    rows = catalog.get("models") if isinstance(catalog, dict) else None
    if not isinstance(rows, list) or len(rows) > 256:
        raise MeshError("INVALID_MODEL_CATALOG")
    matches = [r for r in rows if isinstance(r, dict) and r.get("name") == route.model]
    if (len(matches) != 1 or matches[0].get("model") != route.model
            or _digest(matches[0].get("digest")) != route.digest
            or not _integer(matches[0].get("size"), 1024 * 1024, 1024 ** 4)
            or any(matches[0].get(key) for key in ("remote_host", "remote_model"))):
        raise MeshError("LOCAL_MODEL_PIN_MISMATCH")


def _complete(route, prompt, tokens, deadline):
    _pinned_model(route, deadline)
    # No tool calls, remote URLs, model pulls, images or user-defined options.
    body = {"model": route.model, "prompt": prompt, "stream": False,
            "options": {"num_predict": tokens, "num_ctx": 4096}, "keep_alive": 0}
    data = _http_json(route, "POST", "/api/generate", body, deadline)
    if (not isinstance(data, dict) or data.get("model") != route.model
            or data.get("done") is not True or data.get("error")
            or data.get("tool_calls") or not isinstance(data.get("response"), str)
            or not data["response"].strip() or _size(data["response"]) > MAX_OUTPUT_BYTES
            or re.search(r"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f-\x9f]", data["response"])
            or not _integer(data.get("eval_count"), 1, tokens)
            or not _integer(data.get("prompt_eval_count"), 0, 4096)):
        raise MeshError("INVALID_COMPLETION")
    if _credential_text(data["response"]):
        raise MeshError("CREDENTIAL_TEXT_BLOCKED")
    return {"route": route.id, "model": route.model,
            "text": data["response"], "input_tokens": data["prompt_eval_count"],
            "output_tokens": data["eval_count"],
            "finish_reason": data.get("done_reason") if data.get("done_reason") in ("stop", "length") else None,
            "cost_tier": "local"}


def _task(payload):
    if not isinstance(payload, dict) or set(payload) - {"prompt", "capability", "max_output_tokens"}:
        raise MeshError("INVALID_TASK_FIELDS")
    prompt, capability = payload.get("prompt"), payload.get("capability")
    tokens = payload.get("max_output_tokens", 256)
    if (not isinstance(prompt, str) or not prompt.strip() or _size(prompt) > MAX_PROMPT_BYTES
            or not isinstance(capability, str) or capability not in CAPABILITIES
            or not _integer(tokens, 1, MAX_OUTPUT_TOKENS)):
        raise MeshError("INVALID_TASK")
    if _credential_text(prompt):
        raise MeshError("CREDENTIAL_TEXT_BLOCKED")
    return prompt, capability, tokens


class MeshRouter:
    """Process-local, shared route circuit and concurrency state; no billing lane."""
    def __init__(self, config):
        if not isinstance(config, list) or not 1 <= len(config) <= MAX_ROUTES:
            raise MeshError("INVALID_ROUTE_COUNT")
        self.routes = tuple(Route.parse(row) for row in config)
        if (len({r.id for r in self.routes}) != len(self.routes)
                or len({(r.host, r.port, r.model) for r in self.routes}) != len(self.routes)):
            raise MeshError("DUPLICATE_ROUTE")
        self.lock = threading.Lock()
        self.states = {r.id: _RouteState() for r in self.routes}
        self.inflight = 0

    @classmethod
    def from_env(cls, env=None):
        env = os.environ if env is None else env
        if env.get("VC_MESH_LOCAL_ONLY") != "1":
            return None
        raw = env.get("VC_MESH_ROUTES", "")
        if not raw or _size(raw) > 16384:
            raise MeshError("INVALID_ROUTE_CONFIG")
        return cls(_json(raw))

    def _candidates(self, capability):
        with self.lock:
            matching = [r for r in self.routes if capability in r.capabilities]
            # Unmeasured routes retain configured priority; use observed
            # reliability and latency only if each candidate has measurements.
            if matching and all(self.states[r.id].attempts >= 3 for r in matching):
                matching.sort(key=lambda r: (1 - self.states[r.id].successes / self.states[r.id].attempts,
                                              self.states[r.id].latency_ms if self.states[r.id].latency_ms is not None else float("inf")))
            return matching

    def _admit(self, route):
        with self.lock:
            state = self.states[route.id]
            now = time.monotonic()
            if state.open_until > now or state.probe:
                return False
            if self.inflight >= GLOBAL_CONCURRENCY or state.inflight >= route.max_concurrency:
                return False
            if state.open_until:
                # Only one request may probe a cooled-down circuit.
                if state.inflight:
                    return False
                state.probe = True
            state.inflight += 1
            self.inflight += 1
            return True

    def _release(self, route, start, error, attempted):
        with self.lock:
            state = self.states[route.id]
            state.inflight -= 1
            self.inflight -= 1
            probe = state.probe
            state.probe = False
            if not attempted:
                return
            state.attempts += 1
            if error is None:
                state.successes += 1
                # Another in-flight request may have just opened the circuit.
                # Only the later controlled half-open probe may close it.
                if probe or not state.open_until:
                    state.failures = 0
                    state.open_until = 0
                    state.last_error = None
                state.latency_ms = round((time.monotonic() - start) * 1000)
            else:
                state.failures += 1
                state.last_error = error.code
                if probe or error.retry_after or state.failures >= FAILURES_TO_OPEN:
                    state.open_until = max(state.open_until,
                                           time.monotonic() + max(COOLDOWN_SECONDS, error.retry_after))

    def _run_task(self, parsed, budget):
        prompt, capability, tokens = parsed
        candidates = self._candidates(capability)
        if not candidates:
            return {"status": "NO_CAPABLE_ROUTE"}
        tried = []
        while True:
            available = False
            for route in candidates:
                if route.id in tried:
                    continue
                if not self._admit(route):
                    continue
                available = True
                start = time.monotonic()
                error = None
                attempted = False
                try:
                    budget.reserve(tokens)
                    attempted = True
                    tried.append(route.id)
                    deadline = min(budget.deadline, start + route.timeout_ms / 1000)
                    result = _complete(route, prompt, tokens, deadline)
                    return {"status": "OK", **result, "routes_attempted": tried}
                except MeshError as exc:
                    error = exc
                    if not attempted:
                        return {"status": exc.code, "routes_attempted": tried}
                except Exception:  # no raw local exception data in job reports
                    error = MeshError("ROUTE_INTERNAL_ERROR")
                    if not attempted:
                        return {"status": error.code, "routes_attempted": tried}
                finally:
                    self._release(route, start, error, attempted)
            if len(tried) == len(candidates):
                return {"status": "ALL_ROUTES_FAILED", "routes_attempted": tried}
            # No indefinite queue: skip unavailable circuits and wait at most
            # until the job deadline for process-local concurrency capacity.
            with self.lock:
                now = time.monotonic()
                can_wait = any(r.id not in tried and self.states[r.id].open_until <= now
                               for r in candidates)
            if not can_wait:
                return {"status": "CIRCUIT_OPEN", "routes_attempted": tried}
            if now >= budget.deadline:
                return {"status": "JOB_DEADLINE", "routes_attempted": tried}
            if not available:
                time.sleep(min(0.02, max(0, budget.deadline - now)))

    def snapshot(self):
        """No prompts, provider content, endpoints or keys in a health snapshot."""
        with self.lock:
            now = time.monotonic()
            return [{"id": r.id, "model": r.model, "capabilities": sorted(r.capabilities),
                     "attempts": self.states[r.id].attempts, "successes": self.states[r.id].successes,
                     "consecutive_failures": self.states[r.id].failures,
                     "last_success_latency_ms": self.states[r.id].latency_ms,
                     "last_error": self.states[r.id].last_error,
                     "circuit": ("OPEN" if self.states[r.id].open_until > now else
                                 "HALF_OPEN" if self.states[r.id].open_until else "CLOSED"),
                     "inflight": self.states[r.id].inflight, "cost_tier": "local"}
                    for r in self.routes]

    def run(self, payload):
        if not isinstance(payload, dict):
            raise MeshError("INVALID_MESH_PAYLOAD")
        mode = payload.get("mode")
        if mode == "cascade":
            tasks = [_task({key: value for key, value in payload.items() if key != "mode"})]
        elif mode == "fan_out" and set(payload) == {"mode", "tasks"}:
            rows = payload["tasks"]
            if not isinstance(rows, list) or not 1 <= len(rows) <= MAX_TASKS:
                raise MeshError("INVALID_TASK_COUNT")
            tasks = [_task(row) for row in rows]  # validate all before any request
        else:
            raise MeshError("INVALID_MESH_MODE")
        budget = _Budget()
        if mode == "cascade":
            results = [self._run_task(tasks[0], budget)]
        else:
            with ThreadPoolExecutor(max_workers=GLOBAL_CONCURRENCY) as executor:
                results = list(executor.map(lambda t: self._run_task(t, budget), tasks))
        # Never pass off a partial batch as a successfully finished job.
        if any(result.get("status") != "OK" for result in results):
            if mode == "cascade":
                raise MeshError(results[0]["status"])
            raise MeshError("FAN_OUT_INCOMPLETE")
        return {"status": "OK", "policy": "LOCAL_ONLY", "mode": mode,
                "results": results, "budget": budget.report(), "routes": self.snapshot()}
