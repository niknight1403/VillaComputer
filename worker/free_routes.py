"""Free Route Hunter gateway client: strict free-only, read-only, zero cost.

Consumes the capability manifest of niknight1403/Free-Route-hunter
(pinned in tools/free-route-hunter/PROVENANCE.md) without importing its code.

The rules are the ones the gateway itself publishes and enforces:
  * HTTPS everywhere except loopback HTTP;
  * no userinfo, query or fragment in the base URL;
  * no redirects are followed;
  * the response is bounded and validated against the exact schema;
  * every route must be ``free_only`` with ``cost`` 0, otherwise the whole
    manifest is rejected instead of silently filtered;
  * the revision must match the canonical hash of the payload.

A missing or unreachable gateway is reported as such. Nothing here invents a
route, a provider or an availability claim.
"""
import hashlib
import json
import re
from urllib.error import HTTPError, URLError
from urllib.parse import urlsplit
from urllib.request import HTTPRedirectHandler, Request, build_opener

MAX_BYTES = 1024 * 1024
TIMEOUT_SECONDS = 15
FREE_ONLY_HEADER = {"X-Route-Hunter-Free-Only": "1"}
LOOPBACK_HOSTS = ("localhost", "127.0.0.1", "::1")
ALLOWED_PATHS = ("", "/", "/v1", "/v1/")
ROUTE_KINDS = ("llm", "api", "mcp", "plugins", "plugin")
MANIFEST_FIELDS = {
    "schema_version", "catalog_version", "policy", "live_verified",
    "model_discovery_endpoint", "inference_endpoint", "routes", "revision",
}
ROUTE_FIELDS = {
    "id", "kind", "label", "capabilities", "configured_status",
    "execution", "free_only", "cost",
}

# Statuses a caller may report. No status means "it works".
NOT_CONFIGURED = "NOT_CONFIGURED"
INVALID_CONFIG = "INVALID_CONFIG"
UNREACHABLE = "UNREACHABLE"
UNAUTHORIZED = "UNAUTHORIZED"
RATE_LIMITED = "RATE_LIMITED"
GATEWAY_ERROR = "GATEWAY_ERROR"
SCHEMA_INVALID = "SCHEMA_INVALID"
OK = "OK"


class ManifestError(ValueError):
    """The gateway answered, but not with a manifest this client accepts."""


class GatewayError(Exception):
    """A request failed. The message is a local code, never response content."""

    def __init__(self, status, http_status=0):
        super().__init__(status)
        self.status = status
        self.http_status = http_status


class _NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, *args, **kwargs):
        return None


def parse_base(base_url, key=""):
    """Validate the configured base URL. Returns (url, hostname)."""
    base = urlsplit(base_url or "")
    if base.username or base.password or base.query or base.fragment:
        raise ValueError("base URL must not carry credentials, query or fragment")
    if base.path not in ALLOWED_PATHS:
        raise ValueError("base URL path must be empty or /v1")
    if not base.hostname:
        raise ValueError("base URL has no host")
    if base.scheme == "http":
        if base.hostname not in LOOPBACK_HOSTS:
            raise ValueError("plain HTTP is only allowed on loopback")
    elif base.scheme != "https":
        raise ValueError("base URL must use HTTPS")
    if not key and base.hostname not in LOOPBACK_HOSTS:
        raise ValueError("a gateway key is required outside loopback")
    return f"{base.scheme}://{base.netloc}/v1/capabilities", base.hostname


def _canonical(payload):
    return json.dumps(payload, sort_keys=True, separators=(",", ":"), ensure_ascii=True)


def validate_manifest(data):
    """Reject anything that is not exactly the published manifest."""
    if not isinstance(data, dict) or set(data) != MANIFEST_FIELDS:
        raise ManifestError("unexpected manifest fields")
    if type(data["schema_version"]) is not int or data["schema_version"] != 1:
        raise ManifestError("unsupported schema version")
    if data["policy"] != "STRICT_FREE_ONLY":
        raise ManifestError("gateway is not strict free-only")
    if data["live_verified"] is not False:
        raise ManifestError("manifest claims live verification")
    if data["model_discovery_endpoint"] != "/v1/models":
        raise ManifestError("unexpected model discovery endpoint")
    if data["inference_endpoint"] != "/v1/chat/completions":
        raise ManifestError("unexpected inference endpoint")
    if not isinstance(data["catalog_version"], str) or not re.fullmatch(r"[A-Za-z0-9._-]{1,64}", data["catalog_version"]):
        raise ManifestError("invalid catalog version")
    routes = data["routes"]
    if not isinstance(routes, list) or len(routes) > 2000:
        raise ManifestError("invalid route list")
    seen = set()
    for row in routes:
        if not isinstance(row, dict) or set(row) != ROUTE_FIELDS:
            raise ManifestError("invalid route fields")
        route_id = row["id"]
        if not isinstance(route_id, str) or not re.fullmatch(r"[A-Za-z0-9._-]{1,128}", route_id):
            raise ManifestError("invalid route id")
        if route_id in seen:
            raise ManifestError("duplicate route id")
        seen.add(route_id)
        if row["free_only"] is not True:
            raise ManifestError("non-free route in a free-only manifest")
        if type(row["cost"]) not in (int, float) or row["cost"] != 0:
            raise ManifestError("route with non-zero cost")
        if row["kind"] not in ROUTE_KINDS:
            raise ManifestError("unknown route kind")
        if row["execution"] != "cli_only":
            raise ManifestError("unexpected execution mode")
        for field in ("label", "configured_status"):
            if not isinstance(row[field], str) or len(row[field]) > 256:
                raise ManifestError("invalid route metadata")
        if not isinstance(row["capabilities"], list) or not all(
                isinstance(c, str) and len(c) <= 128 for c in row["capabilities"]):
            raise ManifestError("invalid capabilities")
    payload = {k: v for k, v in data.items() if k != "revision"}
    expected = hashlib.sha256(_canonical(payload).encode()).hexdigest()
    if data["revision"] != expected:
        raise ManifestError("manifest revision mismatch")
    return data


def fetch_manifest(base_url, key=""):
    """Fetch and validate the manifest. Raises GatewayError or ManifestError."""
    endpoint, hostname = parse_base(base_url, key)
    headers = dict(FREE_ONLY_HEADER)
    if key:
        headers["Authorization"] = "Bearer " + key
    request = Request(endpoint, headers=headers)
    try:
        with build_opener(_NoRedirect()).open(request, timeout=TIMEOUT_SECONDS) as response:
            raw = response.read(MAX_BYTES + 1)
    except HTTPError as error:
        code = error.code
        error.close()  # do not keep the response socket open
        if code in (401, 403):
            raise GatewayError(UNAUTHORIZED, code) from None
        if code == 429:
            raise GatewayError(RATE_LIMITED, code) from None
        if code >= 500:
            raise GatewayError(GATEWAY_ERROR, code) from None
        raise GatewayError(INVALID_CONFIG, code) from None
    except (URLError, OSError):
        raise GatewayError(UNREACHABLE) from None
    if len(raw) > MAX_BYTES:
        raise ManifestError("manifest exceeds the size limit")
    try:
        data = json.loads(raw)
    except (ValueError, UnicodeDecodeError):
        raise ManifestError("manifest is not JSON") from None
    return validate_manifest(data)


def audit(base_url="", key=""):
    """Report the real state of the integration. Never raises for a bad gateway.

    The returned dictionary is stored as the job result, so every field is
    either measured here or explicitly null.
    """
    if not base_url:
        return {"status": NOT_CONFIGURED, "detail": "FREE_ROUTE_HUNTER_BASE_URL is not set"}
    try:
        manifest = fetch_manifest(base_url, key)
    except ValueError as error:
        if isinstance(error, ManifestError):
            return {"status": SCHEMA_INVALID, "detail": str(error)}
        return {"status": INVALID_CONFIG, "detail": str(error)}
    except GatewayError as error:
        return {"status": error.status, "http_status": error.http_status or None}

    by_kind = {}
    for row in manifest["routes"]:
        by_kind[row["kind"]] = by_kind.get(row["kind"], 0) + 1
    return {
        "status": OK,
        "revision": manifest["revision"],
        "catalog_version": manifest["catalog_version"],
        "policy": manifest["policy"],
        "live_verified": manifest["live_verified"],
        "route_count": len(manifest["routes"]),
        "routes_by_kind": by_kind,
        "model_discovery_endpoint": manifest["model_discovery_endpoint"],
        "inference_endpoint": manifest["inference_endpoint"],
    }
