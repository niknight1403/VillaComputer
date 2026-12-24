"""VillaComputer diagnostics worker. Python 3.10+, standard library only."""
import argparse
import errno
import getpass
import hashlib
import http.client
import ipaddress
import json
import os
import re
import secrets
import stat
import sys
import time
import warnings
from urllib.parse import urlsplit


class ProtocolError(Exception):
    """A safe, local diagnostic. Never include remote content or credentials."""


class TemporaryResponseError(ProtocolError):
    """The backend or its gateway is temporarily unavailable."""


def read_server_json(response):
    data = response.read(65537)
    if len(data) > 65536:
        raise ProtocolError("Response too large")
    # A bounded read can return early without raising on a short Content-Length.
    # Treat it like other incomplete reads without retaining the partial body.
    if response.length:
        raise http.client.IncompleteRead(b"", response.length)
    return decode_server_json(data)


def decode_server_json(data):
    try:
        return json.loads(data)
    except (ValueError, RecursionError):
        raise ProtocolError("Invalid server JSON response") from None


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
    return ticks


def linux_metrics(memory_mb):
    metrics = {}
    try:
        first = cpu_ticks()
        time.sleep(0.1)  # Provide a sample even on the first heartbeat or --once.
        latest = cpu_ticks()
        if len(first) == len(latest):
            delta = [end - start for start, end in zip(first, latest)]
            if min(delta) >= 0 and (elapsed := sum(delta)) > 0:
                waiting = sum(delta[3:5])  # idle including iowait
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


# Kinds this worker can execute. Everything else is refused, never faked.
SUPPORTED_KINDS = ("file_analysis", "llm_inference", "optimization_audit",
                   "free_route_audit", "tool_run", "tool_forge_audit", "mesh_inference", "sandbox_run")

if __package__:
    from . import free_routes, tool_runtime, tool_forge, mesh_router, sandbox_runner
    from .experiential import ExperientialGateway, GatewayError
    from .optimization import audit_resources
else:
    import free_routes
    import tool_runtime
    import tool_forge
    import mesh_router
    import sandbox_runner
    from experiential import ExperientialGateway, GatewayError
    from optimization import audit_resources

# A filesystem scan is bounded, so a huge tree cannot run forever.
MAX_DEPTH = 32
MAX_ENTRIES = 200000

# Only these OS errors are worth another attempt; the rest are permanent.
TRANSIENT_ERRNOS = (errno.EAGAIN, errno.EBUSY, errno.ETIMEDOUT, errno.EINTR)


def authorized_root(base=None):
    """The single directory this worker may read. Nothing outside it is reachable."""
    candidate = base or os.environ.get("VC_WORKSPACE") or os.getcwd()
    return os.path.realpath(candidate)


def _inside(base, path):
    try:
        return os.path.commonpath([base, path]) == base
    except ValueError:
        return False


def resolve_target(root, base=None):
    """Resolve a job-supplied path and refuse anything outside the workspace."""
    base = authorized_root(base)
    if not isinstance(root, str) or root == "":
        root = "."
    if os.path.isabs(root):
        target = os.path.realpath(root)
    else:
        target = os.path.realpath(os.path.join(base, root))
    if not _inside(base, target):
        raise PermissionError("path outside the authorized workspace")
    if not os.path.isdir(target):
        raise FileNotFoundError("no such directory inside the authorized workspace")
    return target, base


def _walk(path, totals, remaining, depth=0):
    if depth > MAX_DEPTH or remaining[0] == 0:
        totals["truncated"] = True
        return
    try:
        with os.scandir(path) as entries:
            for entry in entries:
                if remaining[0] == 0 or totals["files"] + totals["dirs"] >= MAX_ENTRIES:
                    totals["truncated"] = True
                    return
                remaining[0] -= 1  # ignored entries still cost an inspection
                try:
                    if entry.is_symlink():
                        continue  # never follow a link out of the tree
                    if entry.is_dir(follow_symlinks=False):
                        totals["dirs"] += 1
                        _walk(entry.path, totals, remaining, depth + 1)
                    elif entry.is_file(follow_symlinks=False):
                        size = entry.stat(follow_symlinks=False).st_size
                        totals["files"] += 1
                        totals["bytes"] += size
                except OSError:
                    totals["truncated"] = True
    except OSError:
        totals["truncated"] = True


# Fixed names only. Never read project metadata, scripts or credentials.
MANIFESTS = {
    "package.json": "node", "pnpm-lock.yaml": "pnpm", "package-lock.json": "npm",
    "npm-shrinkwrap.json": "npm", "yarn.lock": "yarn", "bun.lock": "bun", "bun.lockb": "bun",
    "pyproject.toml": "python", "requirements.txt": "python", "go.mod": "go",
    "Cargo.toml": "rust", "composer.json": "php", "build.gradle": "gradle",
    "build.gradle.kts": "gradle", "Dockerfile": "docker", "app.json": "app-json",
}


def project_inventory(entries):
    files = {item["name"] for item in entries if item["kind"] == "file"}
    stacks = sorted({stack for name, stack in MANIFESTS.items() if name in files})
    return {"detected": stacks, "multiple_node_lockfiles": len({"npm", "pnpm", "yarn", "bun"}.intersection(stacks)) > 1,
            "has_readme": "README.md" in files, "has_gitignore": ".gitignore" in files}


def analyze_files(root, base=None, resume_from=None, start_seq=0, on_checkpoint=None):
    """Measure a directory inside the authorized workspace.

    Resumption unit is one top-level entry: entries are sorted, the checkpoint
    records how many are finished plus the running totals, so a restarted job
    continues instead of recounting. A changed top-level inventory or an
    old checkpoint restarts the count. A crash inside one entry re-walks that
    entry only. Nothing is written and nothing outside the base is touched.
    """
    target, base = resolve_target(root, base)
    entries = []
    scan_incomplete = False
    with os.scandir(target) as scan:
        for scanned, entry in enumerate(scan):
            if scanned >= MAX_ENTRIES:
                scan_incomplete = True
                break
            try:
                if entry.is_symlink():
                    continue  # never follow a link out of the tree
                if entry.is_dir(follow_symlinks=False):
                    entries.append({"name": entry.name, "path": entry.path, "kind": "dir", "size": 0})
                elif entry.is_file(follow_symlinks=False):
                    entries.append({"name": entry.name, "path": entry.path, "kind": "file",
                                    "size": entry.stat(follow_symlinks=False).st_size})
            except OSError:
                scan_incomplete = True
    entries.sort(key=lambda item: item["name"])
    relative_root = os.path.relpath(target, base) if target != base else "."
    # No raw names or absolute paths leave the worker in the checkpoint.
    identity = hashlib.sha256(json.dumps(
        [relative_root, [[item["name"], item["kind"], item["size"]] for item in entries]],
        ensure_ascii=True, separators=(",", ":"),
    ).encode("ascii")).hexdigest()
    state = resume_from if isinstance(resume_from, dict) else {}
    start = state.get("next_index")
    totals = {"files": 0, "dirs": 0, "bytes": 0, "truncated": False}
    saved = state.get("totals")
    if (
        state.get("inventory_sha256") == identity
        and type(start) is int and 0 < start <= len(entries)
        and isinstance(saved, dict)
        and all(type(saved.get(key)) is int and saved[key] >= 0 for key in ("files", "dirs", "bytes"))
        and type(saved.get("truncated")) is bool
        and start <= saved["files"] + saved["dirs"] <= MAX_ENTRIES
    ):
        totals = {key: saved[key] for key in totals}
    else:
        start = 0
    totals["truncated"] |= scan_incomplete
    seq = start_seq
    remaining = [MAX_ENTRIES]  # shared by all nested scans in this attempt
    for index in range(start, len(entries)):
        if totals["files"] + totals["dirs"] >= MAX_ENTRIES:
            totals["truncated"] = True
            break
        item = entries[index]
        if item["kind"] == "dir":
            totals["dirs"] += 1
            _walk(item["path"], totals, remaining)
        elif item["kind"] == "file":
            totals["files"] += 1
            totals["bytes"] += item["size"]
        if on_checkpoint is not None:
            seq += 1
            on_checkpoint(seq, {"next_index": index + 1, "totals": dict(totals), "inventory_sha256": identity})
    return {
        "root": relative_root,
        "files": totals["files"],
        "dirs": totals["dirs"],
        "bytes": totals["bytes"],
        "truncated": totals["truncated"],
        "entries": len(entries),
        "project": project_inventory(entries),
    }


class Worker:
    def __init__(self, base_url, worker, key):
        self.origin = parse_origin(base_url)
        if not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_.-]{0,63}", worker):
            raise ValueError("Invalid VC_WORKER_ID")
        if not re.fullmatch(r"[!-~]{32,256}", key):
            raise ValueError("Invalid VC_WORKER_KEY")
        self.worker = worker
        self.key = key
        self.llm = None
        self.mesh = mesh_router.MeshRouter.from_env() if os.environ.get("VC_MESH_ALLOW_JOB_DATA") == "1" else None
        if os.environ.get("VC_EXPLABS_ALLOW_DATA") == "1":
            self.llm = ExperientialGateway()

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
            if action == "result" and response.status in (502, 503, 504):
                raise TemporaryResponseError(f"{action} HTTP {response.status}")
            if not 200 <= response.status < 300 or (action == "enroll" and response.status != 201):
                raise ProtocolError(f"{action} HTTP {response.status}")
            reply = read_server_json(response)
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
        result = {"id": job["id"], "lease": job["lease"], "output": output}
        try:
            self.post("result", **result)
        except (TemporaryResponseError, TimeoutError, ConnectionError, http.client.IncompleteRead):
            # The server accepts an identical result for the same lease.
            # Do not repeat the heartbeat or take new measurements.
            time.sleep(1)
            self.post("result", **result)
        return f"completed diagnostics {job['id']}"


    # ---- generic job engine ------------------------------------------------
    def _post(self, path, payload):
        """One direct request to an explicit API path. No redirects, no proxies."""
        cls = (http.client.HTTPSConnection if self.origin.scheme == "https"
               else http.client.HTTPConnection)
        conn = cls(self.origin.hostname, self.origin.port, timeout=30)
        try:
            conn.request("POST", path, json.dumps(payload).encode(),
                         {"Authorization": "Bearer " + self.key,
                          "Content-Type": "application/json"})
            response = conn.getresponse()
            if response.status in (502, 503, 504):
                raise TemporaryResponseError(f"{path} HTTP {response.status}")
            if not 200 <= response.status < 300:
                raise ProtocolError(f"{path} HTTP {response.status}")
            reply = read_server_json(response)
            if not isinstance(reply, dict) or reply.get("ok") is not True:
                raise ProtocolError(f"{path} rejected")
            return reply
        finally:
            conn.close()

    def claim(self, kinds, lease_seconds=60):
        """Take the oldest queued job of a kind this worker actually supports."""
        wanted = [kind for kind in kinds if kind in SUPPORTED_KINDS
                  and (kind != "llm_inference" or self.llm is not None)
                  and (kind != "mesh_inference" or self.mesh is not None)
                  and (kind != "sandbox_run" or os.environ.get("VC_SANDBOX_ENABLE") == "1")
                  and (kind not in {"tool_forge_audit", "sandbox_run"} or bool(os.environ.get("VC_WORKSPACE")))]
        if not wanted:
            return None
        reply = self._post("/api/v1/worker/claim",
                           {"worker": self.worker, "kinds": wanted,
                            "lease_seconds": lease_seconds})
        if "job" not in reply:
            raise ProtocolError("Missing job field")
        job = reply["job"]
        if job is None:
            return None
        if (not isinstance(job, dict) or job.get("kind") not in wanted
                or not isinstance(job.get("id"), str)
                or not re.fullmatch(r"[A-Za-z0-9_-]{1,64}", job["id"])):
            raise ProtocolError("Invalid or unsupported job")
        return job

    def event(self, job_id, event_id, event_type, **fields):
        path = f"/api/v1/jobs/{job_id}/events"
        payload = {"worker": self.worker, "event_id": event_id, "type": event_type, **fields}
        try:
            return self._post(path, payload)
        except (TemporaryResponseError, TimeoutError, ConnectionError, http.client.IncompleteRead):
            if event_type != "finished":
                raise
            # applyWorkerEvent deduplicates event_id. Only redeliver the result,
            # never re-execute the job or repeat a provider request.
            time.sleep(1)
            return self._post(path, payload)

    def checkpoint(self, job_id, seq, data):
        return self._post(f"/api/v1/jobs/{job_id}/checkpoints",
                          {"worker": self.worker, "seq": seq, "data": data})

    def run(self, job):
        """Execute one claimed job. Raises on anything it cannot really do."""
        kind = job.get("kind")
        if kind == "llm_inference":
            if self.llm is None:
                raise GatewayError("EXTERNAL_INFERENCE_NOT_ENABLED")
            payload = job.get("payload")
            if not isinstance(payload, dict) or set(payload) - {"messages", "model", "stream", "tools"}:
                raise GatewayError("INVALID_LLM_PAYLOAD")
            if payload.get("model") == "gpt-6.3-astra" and (
                    job.get("max_attempts") != 1 or job.get("attempts") != 1):
                raise GatewayError("CREDIT_JOB_REQUIRES_SINGLE_ATTEMPT")
            return self.llm.complete(payload.get("messages"), payload.get("model"),
                                     payload.get("stream", False), payload.get("tools"))
        if kind == "optimization_audit":
            payload = job.get("payload")
            if payload is None or payload == []:
                payload = {}
            if not isinstance(payload, dict) or set(payload) - {"rules"}:
                raise ValueError("Invalid optimization audit payload")
            return audit_resources(authorized_root(), telemetry(), payload.get("rules"))
        if kind == "free_route_audit":
            # Credentials stay in the worker environment. A job payload is stored
            # in the database, so it must never be able to carry a secret.
            payload = job.get("payload")
            if payload not in (None, {}, []):
                raise ValueError("free_route_audit takes no payload")
            return free_routes.audit(os.environ.get("FREE_ROUTE_HUNTER_BASE_URL", ""),
                                     os.environ.get("FREE_ROUTE_HUNTER_API_KEY", ""))
        if kind in {"tool_forge_audit", "sandbox_run", "mesh_inference"}:
            if kind in {"tool_forge_audit", "sandbox_run"} and not os.environ.get("VC_WORKSPACE"):
                raise ValueError("INFINITY_WORKSPACE_NOT_CONFIGURED")
            if job.get("max_attempts") != 1 or job.get("attempts") != 1:
                raise ValueError("INFINITY_SINGLE_ATTEMPT_REQUIRED")
            payload = job.get("payload")
            if payload in (None, []):
                payload = {}
            if not isinstance(payload, dict):
                raise ValueError("INVALID_INFINITY_PAYLOAD")
            if kind == "tool_forge_audit":
                if set(payload) - {"project"}:
                    raise ValueError("INVALID_TOOL_FORGE_PAYLOAD")
                report = tool_forge.audit_toolchain(payload.get("project", "."), authorized_root())
                if report.get("status") != "OK":
                    raise ValueError("TOOL_FORGE_" + str(report.get("status", "FAILED")))
                return report
            if kind == "sandbox_run":
                if set(payload) - {"profile", "project"}:
                    raise ValueError("INVALID_SANDBOX_PAYLOAD")
                report = sandbox_runner.run_profile(payload.get("profile"), payload.get("project", "."), authorized_root())
                if report.get("status") != "OK":
                    raise ValueError("SANDBOX_" + str(report.get("status", "FAILED")))
                return report
            if self.mesh is None:
                raise ValueError("MESH_NOT_CONFIGURED")
            return self.mesh.run(payload)
        if kind == "tool_run":
            payload = job.get("payload")
            if payload is None or payload == []:
                payload = {}
            if not isinstance(payload, dict) or set(payload) - {"tool", "project"}:
                raise ValueError("Invalid tool_run payload")
            report = tool_runtime.run_tool(payload.get("tool"), payload.get("project", "."),
                                           authorized_root())
            if report.get("status") != tool_runtime.OK:
                # An unavailable runtime or a refused path is not a completed run.
                raise ValueError(f"TOOL_{report.get('status')}")
            return report
        if kind != "file_analysis":
            raise ValueError("unsupported job kind")
        payload = job.get("payload")
        root = payload.get("root", ".") if isinstance(payload, dict) else "."
        if not isinstance(root, str):
            raise ValueError("payload.root must be a string")
        return analyze_files(
            root,
            resume_from=job.get("resume_from"),
            start_seq=int(job.get("checkpoint_seq") or 0),
            on_checkpoint=lambda seq, data: self.checkpoint(job["id"], seq, data),
        )

    def work_once(self, kinds=SUPPORTED_KINDS):
        """Claim, run and report exactly one generic job. Returns a status word."""
        job = self.claim(kinds, lease_seconds=180 if set(kinds) & {"llm_inference", "tool_forge_audit", "sandbox_run", "mesh_inference"} else 60)
        if job is None:
            return "idle"
        job_id = job["id"]
        started = self.event(job_id, "start-" + secrets.token_hex(8), "started")
        if isinstance(started, dict) and isinstance(started.get("job"), dict) and started["job"].get("state") == "CANCEL_REQUESTED":
            self.event(job_id, "cancel-" + secrets.token_hex(8), "cancel_ack")
            return f"cancelled {job_id}"
        try:
            result = self.run(job)
        except Exception as error:  # noqa: BLE001 - classified, never hidden
            transient = isinstance(error, OSError) and error.errno in TRANSIENT_ERRNOS
            if job["kind"] in {"file_analysis", "optimization_audit", "tool_forge_audit", "sandbox_run", "mesh_inference"} and isinstance(error, OSError):
                # OS exceptions may include private absolute paths or device names.
                # Preserve retry classification and a useful code without publishing raw text.
                code = errno.errorcode.get(error.errno, "WORKSPACE_IO_ERROR")
                message = f"{type(error).__name__}: {code}"
            else:
                message = f"{type(error).__name__}: {error}"[:480]
            self.event(job_id, "fail-" + secrets.token_hex(8), "finished", ok=False,
                       error_class="transient" if transient else "fatal",
                       error_message=message)
            return f"failed {job_id}"
        self.event(job_id, "done-" + secrets.token_hex(8), "finished", ok=True, result=result)
        return f"completed {job_id}"

def main():
    parser = argparse.ArgumentParser(description=__doc__)
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--once", action="store_true", help="poll once and exit")
    mode.add_argument("--enroll", action="store_true",
                      help="exchange VC_ENROLL_CODE for a new private VC_KEY_FILE")
    parser.add_argument("--kinds", default=os.environ.get("VC_KINDS", ""),
                        help="comma separated job kinds this worker also executes "
                             "(default: VC_KINDS, otherwise none)")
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
        kinds = [kind.strip() for kind in args.kinds.split(",") if kind.strip()]
        unknown = [kind for kind in kinds if kind not in SUPPORTED_KINDS
                   or (kind == "llm_inference" and worker.llm is None)
                   or (kind == "mesh_inference" and worker.mesh is None)
                   or (kind == "sandbox_run" and os.environ.get("VC_SANDBOX_ENABLE") != "1")
                   or (kind in {"tool_forge_audit", "sandbox_run"} and not os.environ.get("VC_WORKSPACE"))]
        if unknown:
            parser.error("This worker cannot execute: " + ", ".join(unknown))
    except (GatewayError, mesh_router.MeshError, ProtocolError, OSError, http.client.HTTPException, EOFError,
            RecursionError, getpass.GetPassWarning) as error:
        message = str(error) if isinstance(error, (ProtocolError, GatewayError, mesh_router.MeshError)) else type(error).__name__
        print(f"Worker setup failed: {message}", file=sys.stderr)
        return 1
    except (ValueError, KeyError):
        parser.error("Check VC_BASE_URL, VC_WORKER_ID and worker credentials")
    delay = 5
    while True:
        try:
            status = worker.poll()
            if kinds and status == "idle":
                status = worker.work_once(kinds)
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
