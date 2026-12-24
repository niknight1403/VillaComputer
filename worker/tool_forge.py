"""Bounded, read-only host tool inventory for authorized local workspaces.

No fetched code, shell commands, installers, arbitrary arguments, or provider calls.
A local fingerprint is evidence of the probed binary, not a vendor signature.
"""
from dataclasses import dataclass
import hashlib
import os
from pathlib import Path
import re
import selectors
import shutil
import signal
import stat
import subprocess
import tempfile
import time

MAX_SECONDS = 20
PROBE_SECONDS = 3
MAX_OUTPUT = 16_384
MAX_BINARY_BYTES = 128 * 1024 * 1024
MAX_ENTRIES = 4_000
MAX_DIRS = 160
MAX_DEPTH = 12
SKIP = {"node_modules", "vendor", "build", "dist", "target", "__pycache__", "venv", "site-packages"}
MANIFESTS = {
    "package.json": "node", "pnpm-lock.yaml": "pnpm", "package-lock.json": "npm",
    "npm-shrinkwrap.json": "npm", "yarn.lock": "yarn", "bun.lock": "bun",
    "bun.lockb": "bun", "pyproject.toml": "python", "requirements.txt": "python",
    "uv.lock": "uv", "go.mod": "go", "Cargo.toml": "rust", "composer.json": "composer",
    "build.gradle": "gradle", "build.gradle.kts": "gradle", "settings.gradle": "gradle",
    "settings.gradle.kts": "gradle", "pom.xml": "maven", "AndroidManifest.xml": "android",
    "Dockerfile": "docker", "CMakeLists.txt": "cmake", "build.ninja": "ninja",
}
EXTENSIONS = {".py": "python", ".php": "php", ".kt": "kotlin", ".java": "java"}
VERSION = r"[0-9]{1,6}(?:\.[0-9]{1,8}){1,5}(?:[-+._][0-9A-Za-z]{1,16})?"
VERSION_PREFIX = re.compile(r"\A(?:v)?(" + VERSION + r")\s*\Z", re.I)


@dataclass(frozen=True)
class Tool:
    id: str
    binary: str
    stacks: tuple[str, ...]
    capabilities: tuple[str, ...]
    arguments: tuple[str, ...] | None = ("--version",)
    pattern: str | None = None


# Only these locally installed commands can be probed; commands that may load
# plugins, initialize/download runtimes or execute user configuration are listed
# but deliberately not executed until a separately reviewed runtime exists.
TOOLS = (
    Tool("git", "git", (), ("version_control",), pattern=r"^git version (" + VERSION + r")(?:\s|$)"),
    Tool("python", "python3", ("python", "uv"), ("python_runtime",), pattern=r"^Python (" + VERSION + r")(?:\s|$)"),
    Tool("node", "node", ("node", "npm", "pnpm", "yarn", "bun"), ("node_runtime",)),
    Tool("npm", "npm", ("npm",), ("package_manager",)),
    Tool("pnpm", "pnpm", ("pnpm",), ("package_manager",), None),
    Tool("yarn", "yarn", ("yarn",), ("package_manager",), None),
    Tool("bun", "bun", ("bun",), ("package_manager",), None),
    Tool("pip", "pip3", ("python",), ("package_manager",), None),
    Tool("uv", "uv", ("uv",), ("package_manager",), None),
    Tool("java", "java", ("java", "gradle", "maven", "android", "kotlin"), ("jvm_runtime",), ("-version",), r'^(?:openjdk|java) version "(' + VERSION + r')"'),
    Tool("kotlin", "kotlinc", ("kotlin",), ("compiler",), None),
    Tool("php", "php", ("php", "composer"), ("php_runtime",), ("-n", "--version"), r"^PHP (" + VERSION + r")(?:\s|$)"),
    Tool("composer", "composer", ("composer",), ("package_manager",), None),
    Tool("rustc", "rustc", ("rust",), ("compiler",), None),
    Tool("cargo", "cargo", ("rust",), ("package_manager",), None),
    Tool("go", "go", ("go",), ("compiler",), ("version",), r"^go version go(" + VERSION + r")(?:\s|$)"),
    Tool("gradle", "gradle", ("gradle", "android"), ("build_system",), None),
    Tool("maven", "mvn", ("maven",), ("build_system",), None),
    Tool("cmake", "cmake", ("cmake",), ("build_system",), pattern=r"^cmake version (" + VERSION + r")(?:\s|$)"),
    Tool("ninja", "ninja", ("ninja",), ("build_system",)),
    Tool("adb", "adb", ("android",), ("android_tool",), ("version",), r"^Android Debug Bridge version (" + VERSION + r")(?:\s|$)"),
    Tool("sdkmanager", "sdkmanager", ("android",), ("android_sdk",), None),
    Tool("ndk-build", "ndk-build", (), ("android_ndk",), None),
    Tool("emulator", "emulator", ("android",), ("android_emulator",), None),
    Tool("docker", "docker", ("docker",), ("container_runtime",), pattern=r"^Docker version (" + VERSION + r")(?:,|\s|$)"),
    Tool("gh", "gh", (), ("github_cli",), pattern=r"^gh version (" + VERSION + r")(?:\s|$)"),
    Tool("sqlite", "sqlite3", (), ("database_client",), pattern=r"^(" + VERSION + r")(?:\s|$)"),
    Tool("postgres", "psql", (), ("database_client",), pattern=r"^psql \(PostgreSQL\) (" + VERSION + r")(?:\s|$)"),
    Tool("gitleaks", "gitleaks", (), ("secret_scan",), ("version",)),
    Tool("semgrep", "semgrep", (), ("static_analysis",), None),
    Tool("trivy", "trivy", (), ("dependency_scan",), None),
    Tool("pytest", "pytest", (), ("test_runner",), None),
    Tool("playwright", "playwright", (), ("test_runner",), None),
    Tool("vitest", "vitest", (), ("test_runner",), None),
    Tool("aider", "aider", (), ("coding_agent",), None),
    Tool("openhands", "openhands", (), ("coding_agent",), None),
)


def _scanned_stacks(root, target, deadline):
    """Use anchored directory descriptors so link swaps cannot escape root."""
    if os.name != "posix" or not hasattr(os, "O_NOFOLLOW"):
        return [], True
    flags = os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW
    entries, dirs, stacks, truncated = 0, 0, set(), False

    def walk(fd, depth):
        nonlocal entries, dirs, truncated
        dirs += 1
        try:
            with os.scandir(fd) as scan:
                for entry in scan:
                    if entries >= MAX_ENTRIES or time.monotonic() >= deadline:
                        truncated = True
                        return
                    entries += 1
                    if entry.name.startswith(".") or entry.name in SKIP or entry.is_symlink():
                        continue
                    if entry.is_file(follow_symlinks=False):
                        stack = MANIFESTS.get(entry.name) or EXTENSIONS.get(Path(entry.name).suffix)
                        if stack:
                            stacks.add(stack)
                    elif entry.is_dir(follow_symlinks=False):
                        if depth >= MAX_DEPTH or dirs >= MAX_DIRS:
                            truncated = True
                            continue
                        # Both entry inspection and traversal are anchored to fd;
                        # a replacement symlink is rejected by O_NOFOLLOW.
                        child = os.open(entry.name, flags, dir_fd=fd)
                        try:
                            walk(child, depth + 1)
                        finally:
                            os.close(child)
        except OSError:
            truncated = True

    fd = os.open(root, flags)
    try:
        for part in target.relative_to(root).parts:
            child = os.open(part, flags, dir_fd=fd)
            os.close(fd)
            fd = child
        walk(fd, 0)
        return sorted(stacks), truncated
    finally:
        os.close(fd)


def _protected(path):
    """Reject mutable worker-owned executables and every mutable parent.

    This is local OS protection, not remote provenance or process sandboxing.
    A worker running as root cannot satisfy the non-writable test.
    """
    if os.name != "posix" or not hasattr(os, "statvfs"):
        return False
    try:
        for part in (path, *path.parents):
            info = part.stat()
            readonly_mount = bool(os.statvfs(part).f_flag & os.ST_RDONLY)
            if info.st_mode & 0o022 or os.access(part, os.W_OK):
                return False
            if part == path and stat.S_ISREG(info.st_mode) and info.st_mode & (stat.S_ISUID | stat.S_ISGID):
                return False
            # A host-admin-owned path or a genuinely read-only mount supplies
            # a local trust boundary. Foreign user-owned writable files do not.
            if info.st_uid != 0 and not readonly_mount:
                return False
        return True
    except OSError:
        return False


def _trusted_search_path():
    paths = []
    for value in os.get_exec_path():
        try:
            path = Path(value)
            if not path.is_absolute():
                continue
            path = path.resolve(strict=True)
            if path.is_dir() and _protected(path):
                paths.append(str(path))
        except (OSError, RuntimeError):
            continue
    return os.pathsep.join(dict.fromkeys(paths))


def _safe_version(raw, tool):
    # Only the small, numeric version token is retained, never raw stdout/stderr.
    text = raw.decode("ascii", errors="replace")
    for line in text.splitlines()[:8]:
        match = re.match(tool.pattern, line) if tool.pattern else VERSION_PREFIX.fullmatch(line)
        if match:
            return match.group(1)
    return None


def _fingerprint(path, deadline):
    before = path.stat()
    if before.st_size > MAX_BINARY_BYTES or not stat.S_ISREG(before.st_mode):
        return None
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for chunk in iter(lambda: stream.read(262_144), b""):
            if time.monotonic() >= deadline:
                return None
            digest.update(chunk)
    after = path.stat()
    if (before.st_dev, before.st_ino, before.st_size, before.st_mtime_ns) != (
            after.st_dev, after.st_ino, after.st_size, after.st_mtime_ns):
        return None
    return digest.hexdigest()


def _probe(path, tool, deadline, trusted_path):
    """Return (status, version) with bounded stdout/stderr and total time."""
    if os.name != "posix" or not trusted_path:
        return "UNVERIFIED", None
    timeout_at = min(deadline, time.monotonic() + PROBE_SECONDS)
    if timeout_at <= time.monotonic():
        return "TIMEOUT", None
    with tempfile.TemporaryDirectory(prefix="vc-tool-forge-") as temp:
        env = {"PATH": trusted_path, "LANG": "C", "LC_ALL": "C", "HOME": temp,
               "TMPDIR": temp, "XDG_CONFIG_HOME": temp, "XDG_CACHE_HOME": temp,
               "GIT_CONFIG_NOSYSTEM": "1", "GIT_CONFIG_GLOBAL": os.devnull,
               "GOTOOLCHAIN": "local", "GOENV": "off", "NPM_CONFIG_OFFLINE": "true",
               "NPM_CONFIG_UPDATE_NOTIFIER": "false", "GH_NO_UPDATE_NOTIFIER": "1",
               "GH_NO_EXTENSION_UPDATE_NOTIFIER": "1",
               "NPM_CONFIG_USERCONFIG": os.devnull, "NPM_CONFIG_GLOBALCONFIG": os.devnull}
        with subprocess.Popen([str(path), *tool.arguments], cwd=temp, env=env,
                              stdin=subprocess.DEVNULL, stdout=subprocess.PIPE,
                              stderr=subprocess.STDOUT, start_new_session=True) as child:
            output = bytearray()
            finished = False
            try:
                with selectors.DefaultSelector() as selector:
                    selector.register(child.stdout, selectors.EVENT_READ)
                    while True:
                        remaining = timeout_at - time.monotonic()
                        if remaining <= 0 or not selector.select(remaining):
                            return "TIMEOUT", None
                        chunk = os.read(child.stdout.fileno(), min(4096, MAX_OUTPUT - len(output) + 1))
                        if not chunk:
                            break
                        output.extend(chunk)
                        if len(output) > MAX_OUTPUT:
                            return "FAILED", None
                try:
                    exit_code = child.wait(timeout=max(0, timeout_at - time.monotonic()))
                    finished = True
                    if exit_code != 0:
                        return "FAILED", None
                except subprocess.TimeoutExpired:
                    return "TIMEOUT", None
                version = _safe_version(output, tool)
                return ("READY", version) if version else ("UNVERIFIED", None)
            finally:
                # Stop the full group on timeout/cap/error if the process has
                # not been reaped. Avoid signaling a reused PID after success.
                if not finished:
                    try:
                        os.killpg(child.pid, signal.SIGKILL)
                    except ProcessLookupError:
                        pass


def _row(tool, required, deadline, trusted_path):
    row = {"id": tool.id, "required": required, "status": "UNVERIFIED", "version": None,
           "provenance_sha256": None, "health_check": "NOT_RUN",
           "capabilities": list(tool.capabilities), "install_status": "UNVERIFIED"}
    if time.monotonic() >= deadline:
        row.update(status="TIMEOUT", health_check="BUDGET_EXHAUSTED")
        return row
    try:
        location = shutil.which(tool.binary)
        if not location:
            row.update(status="MISSING", install_status="BLOCKED_APPROVAL")
            return row
        path = Path(location)
        if not path.is_absolute():
            row.update(status="QUARANTINED", install_status="BLOCKED_TRUST")
            return row
        path = path.resolve(strict=True)
        if not path.is_file() or not _protected(path):
            row.update(status="QUARANTINED", install_status="BLOCKED_TRUST")
            return row
        digest = _fingerprint(path, deadline)
        if digest is None:
            row.update(install_status="BLOCKED_VERSION")
            return row
        row["provenance_sha256"] = digest
        if tool.arguments is None:
            return row
        row["status"], row["version"] = _probe(path, tool, deadline, trusted_path)
        row["health_check"] = {
            "READY": "VERSION_OK", "UNVERIFIED": "VERSION_UNPARSED", "FAILED": "FAILED",
            "TIMEOUT": "TIMEOUT",
        }[row["status"]]
        if row["status"] == "READY":
            row["install_status"] = "NOT_REQUIRED"
        return row
    except (OSError, ValueError, RuntimeError, subprocess.SubprocessError):
        row.update(status="FAILED", health_check="FAILED", version=None)
        return row


def audit_toolchain(project=".", base=None):
    """Find tools for a bounded workspace scan; install nothing.

    Job payload is only a relative path, never tool names, executable paths,
    installation commands, credentials, or user-supplied subprocess arguments.
    """
    report = {"status": "FAILED", "project_stacks": [], "tools": [],
              "scan_truncated": False, "install_performed": False}
    try:
        if not isinstance(project, str) or not project or len(project) > 1024 or "\0" in project:
            return report
        path = Path(project)
        if path.is_absolute() or ".." in path.parts:
            report["status"] = "OUTSIDE_WORKSPACE"
            return report
        root = Path(base or os.environ.get("VC_WORKSPACE") or os.getcwd()).resolve(strict=True)
        target = (root / path).resolve(strict=False)
        if not target.is_relative_to(root):
            report["status"] = "OUTSIDE_WORKSPACE"
            return report
        if not target.is_dir():
            report["status"] = "NOT_A_DIRECTORY"
            return report
        deadline = time.monotonic() + MAX_SECONDS
        stacks, truncated = _scanned_stacks(root, target, deadline)
        trusted_path = _trusted_search_path()
        report.update(status="OK", project_stacks=stacks, scan_truncated=truncated)
        report["tools"] = [_row(tool, tool.id == "git" or bool(set(stacks).intersection(tool.stacks)),
                                deadline, trusted_path) for tool in TOOLS]
        return report
    except (OSError, ValueError, RuntimeError):
        return report
