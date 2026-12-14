"""VillaComputer diagnostics worker. Python 3.10+, standard library only."""
import argparse
import http.client
import ipaddress
import json
import os
import re
import sys
import time
from urllib.parse import urlsplit


class ProtocolError(Exception):
    """A safe, local diagnostic. Never include remote content or credentials."""


def parse_origin(value):
    if not re.fullmatch(r"https?://[A-Za-z0-9.\[\]:_-]+/?", value):
        raise ValueError("VC_BASE_URL must be an HTTP(S) origin")
    url = urlsplit(value)
    if not url.hostname or url.netloc.endswith(":") or url.port == 0:
        raise ValueError("Invalid host or port")
    if url.scheme == "http" and url.hostname != "localhost":
        if not ipaddress.ip_address(url.hostname).is_loopback:
            raise ValueError("HTTP requires loopback")
    return url


def cpu_ticks():
    with open("/proc/stat", encoding="ascii") as stat:
        fields = stat.readline().split()
    if len(fields) < 5 or fields[0] != "cpu":
        raise ValueError("Missing aggregate CPU counters")
    # guest and guest_nice are already included in user and nice.
    ticks = [int(value) for value in fields[1:9]]
    if min(ticks) < 0:
        raise ValueError("Invalid CPU counters")
    return sum(ticks), sum(ticks[3:5])  # total, idle including iowait


def linux_metrics(memory_mb):
    metrics = {}
    try:
        total, idle = cpu_ticks()
        time.sleep(0.1)  # Provide a sample even on the first heartbeat or --once.
        end_total, end_idle = cpu_ticks()
        elapsed, waiting = end_total - total, end_idle - idle
        if elapsed > 0 and 0 <= waiting <= elapsed:
            metrics["cpu_pct"] = round(100 * (elapsed - waiting) / elapsed)
    except (OSError, ValueError):
        pass
    try:
        with open("/proc/meminfo", encoding="ascii") as meminfo:
            for line in meminfo:
                match = re.fullmatch(r"MemAvailable:\s+(\d+)\s+kB\s*", line)
                if match:
                    available = int(match[1]) // 1024
                    if memory_mb > 0 and available <= memory_mb:
                        metrics["available_mb"] = available
                    break
    except (OSError, ValueError):
        pass
    return metrics


def telemetry():
    # Total physical host RAM, not a container quota.
    memory_mb = 0
    try:
        pages = os.sysconf("SC_PHYS_PAGES")
        page_size = os.sysconf("SC_PAGE_SIZE")
        if pages > 0 and page_size > 0:
            memory_mb = pages * page_size // (1024 * 1024)
    except (AttributeError, OSError, ValueError):
        pass  # 0 denotes an unavailable measurement.
    cpus = os.cpu_count()
    if not cpus:
        raise ProtocolError("CPU count unavailable")
    measurements = {"cpu_count": cpus, "memory_mb": memory_mb}
    if sys.platform == "linux":
        measurements.update(linux_metrics(memory_mb))
    return measurements


class Worker:
    def __init__(self, base_url, worker, key):
        self.origin = parse_origin(base_url)
        if not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_.-]{0,63}", worker):
            raise ValueError("Invalid VC_WORKER_ID")
        if not re.fullmatch(r"[!-~]{32,256}", key):
            raise ValueError("Invalid VC_WORKER_KEY")
        self.worker = worker
        self.key = key

    def post(self, action, **fields):
        # Direct connection. No redirects, cookies, or proxy environment variables.
        cls = (http.client.HTTPSConnection if self.origin.scheme == "https"
               else http.client.HTTPConnection)
        conn = cls(self.origin.hostname, self.origin.port, timeout=10)
        try:
            conn.request("POST", "/api/v1/compute/" + action,
                         json.dumps({"worker": self.worker, **fields}).encode(),
                         {"Authorization": "Bearer " + self.key,
                          "Content-Type": "application/json"})
            response = conn.getresponse()
            if not 200 <= response.status < 300:
                raise ProtocolError(f"{action} HTTP {response.status}")
            data = response.read(65537)
            if len(data) > 65536:
                raise ProtocolError("Response too large")
            reply = json.loads(data)
            if not isinstance(reply, dict) or reply.get("ok") is not True:
                raise ProtocolError(f"{action} rejected")
            return reply
        finally:
            conn.close()

    def poll(self):
        measurements = telemetry()
        reply = self.post("heartbeat", **measurements)
        if "job" not in reply:
            raise ProtocolError("Missing job field")
        job = reply["job"]
        if job is None:
            return "idle"
        if (not isinstance(job, dict) or job.get("kind") != "diagnostics"
                or type(job.get("id")) is not int or job["id"] <= 0
                or not isinstance(job.get("lease"), str)
                or not re.fullmatch(r"[0-9a-fA-F]{32}", job["lease"])):
            raise ProtocolError("Invalid or unsupported job")
        # No shell, user-supplied arguments, paths or executable payloads.
        output = json.dumps({**measurements, "platform": sys.platform,
                             "timestamp": int(time.time())})
        self.post("result", id=job["id"], lease=job["lease"], output=output)
        return f"completed diagnostics {job['id']}"


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--once", action="store_true", help="poll once and exit")
    args = parser.parse_args()
    try:
        worker = Worker(os.environ["VC_BASE_URL"], os.environ["VC_WORKER_ID"],
                        os.environ["VC_WORKER_KEY"])
    except (ValueError, KeyError):
        parser.error("Check VC_BASE_URL, VC_WORKER_ID and VC_WORKER_KEY")
    delay = 5
    while True:
        try:
            status = worker.poll()
            if args.once or status != "idle":
                print(status, flush=True)
            if args.once:
                return 0
            delay = 5
        except (ProtocolError, OSError, http.client.HTTPException, ValueError,
                RecursionError) as error:
            message = str(error) if isinstance(error, ProtocolError) else type(error).__name__
            print(f"Worker error: {message}", file=sys.stderr, flush=True)
            if args.once:
                return 1
            delay = min(delay * 2, 60)
        time.sleep(delay)


if __name__ == "__main__":
    try:
        sys.exit(main())
    except KeyboardInterrupt:
        sys.exit(130)
