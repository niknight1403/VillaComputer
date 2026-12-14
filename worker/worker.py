"""VillaComputer diagnostics worker. Python 3.10+, standard library only."""
import argparse
import getpass
import http.client
import ipaddress
import json
import os
import re
import stat
import sys
import time
import warnings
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


def read_key(path):
    if os.name != "posix":
        raise ValueError("VC_KEY_FILE requires POSIX file permissions")
    fd = os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
    with os.fdopen(fd, "rb") as stream:
        info = os.fstat(fd)
        if (not stat.S_ISREG(info.st_mode) or info.st_uid != os.geteuid()
                or info.st_mode & 0o077):
            raise ValueError("VC_KEY_FILE must be private")
        return stream.read(258).decode("ascii").removesuffix("\n")


def enrollment_code():
    if "VC_ENROLL_CODE" in os.environ:
        return os.environ["VC_ENROLL_CODE"]
    with warnings.catch_warnings():
        # Refuse the fallback to an echoed prompt when no secure TTY exists.
        warnings.simplefilter("error", getpass.GetPassWarning)
        return getpass.getpass("Enrollment code: ")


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
            if not 200 <= response.status < 300 or (action == "enroll" and response.status != 201):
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

    def enroll(self, path):
        if not re.fullmatch(r"[a-f0-9]{64}", self.key):
            raise ValueError("Invalid enrollment code")
        if os.name != "posix":
            raise ValueError("VC_KEY_FILE requires POSIX file permissions")
        # Reserve the destination before consuming a single-use code.
        fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
        try:
            with os.fdopen(fd, "wb") as stream:
                os.fchmod(fd, 0o600)
                key = self.post("enroll").get("key")
                if not isinstance(key, str) or not re.fullmatch(r"[a-f0-9]{64}", key):
                    raise ProtocolError("Invalid enrollment response")
                stream.write((key + "\n").encode("ascii"))
                stream.flush()
                os.fsync(fd)
        except BaseException:
            os.unlink(path)
            raise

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
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--once", action="store_true", help="poll once and exit")
    mode.add_argument("--enroll", action="store_true",
                      help="exchange VC_ENROLL_CODE for a new private VC_KEY_FILE")
    args = parser.parse_args()
    try:
        origin, name = os.environ["VC_BASE_URL"], os.environ["VC_WORKER_ID"]
        path = os.environ.get("VC_KEY_FILE")
        if args.enroll:
            if not path:
                parser.error("--enroll requires VC_KEY_FILE")
            Worker(origin, name, enrollment_code()).enroll(path)
            print("Enrolled. Worker key saved.")
            return 0
        key = read_key(path) if path is not None else os.environ["VC_WORKER_KEY"]
        worker = Worker(origin, name, key)
    except (ProtocolError, OSError, http.client.HTTPException, EOFError,
            RecursionError, getpass.GetPassWarning) as error:
        message = str(error) if isinstance(error, ProtocolError) else type(error).__name__
        print(f"Worker setup failed: {message}", file=sys.stderr)
        return 1
    except (ValueError, KeyError):
        parser.error("Check VC_BASE_URL, VC_WORKER_ID and worker credentials")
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
