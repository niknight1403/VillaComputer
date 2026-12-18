#!/usr/bin/env python3
"""Verify a running VillaComputer API container against its real contract.

Used by .github/workflows/container.yml after the image is started, and usable
by hand against any origin. It checks only what the service actually answers:
nothing here asserts a capability the backend does not claim.
"""
import json
import sys
import urllib.error
import urllib.request
from urllib.parse import urlsplit

HEALTH_ROUTE = "/api.php?route=/api/v1/health"
PROTECTED_ROUTE = "/api.php?route=/api/v1/state"
TIMEOUT = 10


def fetch(origin, route):
    """Return (status, body_text). HTTP errors are returned, not raised."""
    request = urllib.request.Request(origin + route, headers={"Accept": "application/json"})
    try:
        with urllib.request.urlopen(request, timeout=TIMEOUT) as response:
            return response.status, response.read(65537).decode("utf-8", "replace")
    except urllib.error.HTTPError as error:
        return error.code, error.read(65537).decode("utf-8", "replace")
    except (urllib.error.URLError, OSError):
        # No answer at all. Reported as status 0 so the caller can say so.
        return 0, ""


def main(argv):
    if len(argv) not in (2, 3):
        print("usage: verify_container_health.py <origin> [expected-revision]", file=sys.stderr)
        return 2
    origin = argv[1].rstrip("/")
    expected_revision = argv[2] if len(argv) == 3 else ""
    parts = urlsplit(origin)
    if parts.scheme not in ("http", "https") or not parts.hostname or parts.path not in ("", "/"):
        print("origin must be a bare http(s) origin", file=sys.stderr)
        return 2

    failures = []

    status, body = fetch(origin, HEALTH_ROUTE)
    if status != 200:
        failures.append(f"health returned {status}, expected 200")
    try:
        health = json.loads(body)
    except ValueError:
        health = None
        failures.append("health did not return JSON")

    if isinstance(health, dict):
        expected = {
            "ok": True,
            "service": "VillaComputer Backend",
            "schema_version": "1.3",
            "sqlite_driver": "pdo_sqlite",
        }
        for key, value in expected.items():
            if health.get(key) != value:
                failures.append(f"health.{key} is {health.get(key)!r}, expected {value!r}")
        # A freshly started container has no worker and no LLM route. It must say
        # so instead of advertising capacity it does not have.
        capabilities = health.get("capabilities")
        if not isinstance(capabilities, dict):
            failures.append("health.capabilities is missing")
        else:
            if capabilities.get("compute_workers") != "NOT_CONFIGURED":
                failures.append(
                    f"health.capabilities.compute_workers is {capabilities.get('compute_workers')!r}, "
                    "expected NOT_CONFIGURED on a fresh container")
            if capabilities.get("llm_inference") != "NOT_CONFIGURED":
                failures.append(
                    f"health.capabilities.llm_inference is {capabilities.get('llm_inference')!r}, "
                    "expected NOT_CONFIGURED without a configured gateway")
        if expected_revision:
            if health.get("build_revision") != expected_revision:
                failures.append(
                    f"health.build_revision is {health.get('build_revision')!r}, "
                    f"expected the built commit {expected_revision!r}")

    status, _ = fetch(origin, PROTECTED_ROUTE)
    if status != 401:
        failures.append(f"unauthenticated state returned {status}, expected 401")

    if failures:
        print("container verification FAILED", file=sys.stderr)
        for failure in failures:
            print(f"  - {failure}", file=sys.stderr)
        return 1
    print(f"container verification OK: {json.dumps(health, sort_keys=True)}")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
