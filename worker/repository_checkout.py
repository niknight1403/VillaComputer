"""Operator-authorized, exact-commit source snapshot from an existing local Git mirror.

No fetch, checkout hook, credentials, provider request or source execution. This
is a local staging primitive, not a remote checkout, build or release receipt.
Only a private operator registry can authorize a mirror plus immutable commit.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
from pathlib import Path
import re
import shutil
import signal
import stat
import subprocess
import tempfile
import time

OID = re.compile(r"[0-9a-f]{40}\Z")
REPO = re.compile(r"[A-Za-z0-9][A-Za-z0-9-]{0,38}/[A-Za-z0-9][A-Za-z0-9_.-]{0,99}\Z")
PART = re.compile(r"[A-Za-z0-9_.-]{1,128}\Z")
ROUTE_PART = re.compile(r"\[[A-Za-z0-9_][A-Za-z0-9_-]{0,125}\]\Z")
MAX_FILES = 2000
MAX_TREE = 2 * 1024 * 1024
MAX_BLOB = 4 * 1024 * 1024
MAX_TOTAL = 32 * 1024 * 1024
MAX_REGISTRY = 16384
WALL_SECONDS = 90


class CheckoutError(RuntimeError):
    """Fixed diagnostic codes; do not emit host paths or command output."""


def _private_directory(path):
    if os.name != "posix":
        raise CheckoutError("POSIX_REQUIRED")
    try:
        p = Path(path)
        info = p.lstat()
        if not stat.S_ISDIR(info.st_mode) or info.st_uid != os.geteuid() or info.st_mode & 0o077:
            raise CheckoutError("PRIVATE_DIRECTORY_REQUIRED")
        return p.resolve(strict=True)
    except OSError as exc:
        raise CheckoutError("PRIVATE_DIRECTORY_REQUIRED") from exc


def _parts(value, *, source_tree=False):
    if not isinstance(value, str) or not value or len(value) > 240:
        raise CheckoutError("UNSAFE_PATH")
    parts = value.split("/")
    if any(not (PART.fullmatch(p) or source_tree and ROUTE_PART.fullmatch(p)) or p.lower() in {".", "..", ".git", ".gitmodules"} for p in parts):
        raise CheckoutError("UNSAFE_PATH")
    return parts


def _registry(path):
    try:
        fd = os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
        with os.fdopen(fd, "rb") as stream:
            info = os.fstat(stream.fileno())
            if not stat.S_ISREG(info.st_mode) or info.st_uid != os.geteuid() or info.st_mode & 0o077:
                raise CheckoutError("PRIVATE_REGISTRY_REQUIRED")
            raw = stream.read(MAX_REGISTRY + 1)
        if len(raw) > MAX_REGISTRY:
            raise CheckoutError("REGISTRY_LIMIT")
        def unique(pairs):
            obj = {}
            for k, v in pairs:
                if k in obj:
                    raise CheckoutError("INVALID_REGISTRY")
                obj[k] = v
            return obj
        value = json.loads(raw, object_pairs_hook=unique)
    except (OSError, ValueError, UnicodeError, RecursionError) as exc:
        raise CheckoutError("INVALID_REGISTRY") from exc
    if not isinstance(value, dict) or set(value) != {"version", "repositories"} or type(value["version"]) is not int or value["version"] != 1:
        raise CheckoutError("INVALID_REGISTRY")
    entries = value["repositories"]
    if not isinstance(entries, dict) or not 1 <= len(entries) <= 32:
        raise CheckoutError("INVALID_REGISTRY")
    for repo, entry in entries.items():
        if not REPO.fullmatch(repo) or not isinstance(entry, dict) or set(entry) != {"mirror", "commit"}:
            raise CheckoutError("INVALID_REGISTRY")
        _parts(entry["mirror"])
        if not isinstance(entry["commit"], str) or not OID.fullmatch(entry["commit"]):
            raise CheckoutError("INVALID_REGISTRY")
    return entries


def _trusted_git():
    # No PATH lookup or checkout-provided executables. The operator must install
    # a normal distribution Git binary in one of these protected locations.
    for name in ("/usr/bin/git", "/bin/git"):
        p = Path(name)
        try:
            actual = p.resolve(strict=True)
            chain = (actual, *actual.parents)
            if actual.is_file() and all(x.stat().st_uid == 0 and not x.stat().st_mode & 0o022 for x in chain):
                return str(actual)
        except OSError:
            pass
    raise CheckoutError("TRUSTED_GIT_UNAVAILABLE")


def _git(mirror, args, limit, deadline, *, git=None):
    """Read only fixed Git object commands. Bound bytes, wall time and process lifetime."""
    remaining = deadline - time.monotonic()
    if remaining <= 0:
        raise CheckoutError("TIME_LIMIT")
    env = {"PATH":"/usr/bin:/bin", "HOME":"/nonexistent", "LANG":"C", "LC_ALL":"C",
           "GIT_CONFIG_NOSYSTEM":"1", "GIT_CONFIG_GLOBAL":"/dev/null", "GIT_TERMINAL_PROMPT":"0",
           "GIT_NO_REPLACE_OBJECTS":"1", "GIT_NO_LAZY_FETCH":"1", "GIT_OPTIONAL_LOCKS":"0",
           "GIT_ALLOW_PROTOCOL":"", "GIT_PROTOCOL_FROM_USER":"0"}
    # A tmpfile avoids unbounded buffering of stdout in memory. RLIMIT_FSIZE
    # bounds malicious output even while the child runs, rather than after it exits.
    import resource
    def constrain():
        resource.setrlimit(resource.RLIMIT_FSIZE, (limit + 1, limit + 1))
    with tempfile.TemporaryFile() as output:
        try:
            proc = subprocess.Popen([git or _trusted_git(), "--no-replace-objects", "--git-dir", str(mirror),
                "-c", "core.hooksPath=/dev/null", "-c", "core.fsmonitor=false", *args],
                cwd="/", env=env, stdin=subprocess.DEVNULL, stdout=output, stderr=subprocess.DEVNULL,
                start_new_session=True, preexec_fn=constrain)
            try:
                status = proc.wait(timeout=min(remaining, 12))
            except subprocess.TimeoutExpired as exc:
                os.killpg(proc.pid, signal.SIGKILL)
                proc.wait(timeout=5)
                raise CheckoutError("TIME_LIMIT") from exc
            output.seek(0)
            data = output.read(limit + 1)
            if len(data) > limit:
                raise CheckoutError("OUTPUT_LIMIT")
            if status != 0:
                raise CheckoutError("GIT_OBJECT_READ_FAILED")
            return data
        except (OSError, subprocess.SubprocessError) as exc:
            raise CheckoutError("GIT_OBJECT_READ_FAILED") from exc


def snapshot(registry, mirror_root, workspace_root, repository, *, _include_manifest=False):
    """Return a measured, isolated source directory and exact Git object evidence.

    Registry/mirror roots are operator-controlled and must not be concurrently
    mutated by an untrusted process. No mutable ref or untrusted argument is used.
    """
    if not isinstance(repository, str) or not REPO.fullmatch(repository):
        raise CheckoutError("INVALID_REPOSITORY")
    sources = _registry(registry)
    if repository not in sources:
        raise CheckoutError("REPOSITORY_NOT_AUTHORIZED")
    entry = sources[repository]
    root = _private_directory(mirror_root)
    work = _private_directory(workspace_root)
    if root == work or root in work.parents or work in root.parents:
        raise CheckoutError("SEPARATE_WORKSPACE_REQUIRED")
    mirror = root
    for part in _parts(entry["mirror"]):
        mirror = mirror / part
        try:
            info = mirror.lstat()
            if not stat.S_ISDIR(info.st_mode) or info.st_uid != os.geteuid() or info.st_mode & 0o022:
                raise CheckoutError("UNSAFE_MIRROR")
        except OSError as exc:
            raise CheckoutError("UNSAFE_MIRROR") from exc
    # Refuse alternate object stores and externally redirected key paths.
    # This local-only primitive assumes the mirror is owned by the operator.
    try:
        for relative in ("objects", "objects/info", "objects/pack", "config", "HEAD"):
            obj = mirror / relative
            if obj.is_symlink() or obj.exists() and (obj.stat().st_uid != os.geteuid() or obj.stat().st_mode & 0o022):
                raise CheckoutError("UNSAFE_MIRROR")
        for relative in ("objects/info/alternates", "objects/info/http-alternates", "commondir", "shallow"):
            obj = mirror / relative
            if obj.exists() or obj.is_symlink():
                raise CheckoutError("UNSUPPORTED_MIRROR_LAYOUT")
    except OSError as exc:
        raise CheckoutError("UNSAFE_MIRROR") from exc
    deadline = time.monotonic() + WALL_SECONDS
    git = _trusted_git()
    read = lambda args, cap: _git(mirror, args, cap, deadline, git=git)
    commit = entry["commit"]
    if read(["rev-parse","--is-bare-repository"],16).strip() != b"true":
        raise CheckoutError("BARE_MIRROR_REQUIRED")
    if read(["cat-file","-t",commit],16).strip() != b"commit":
        raise CheckoutError("PIN_NOT_COMMIT")
    # Verify the pinned commit bytes, not a name or replacement object.
    commit_data = read(["cat-file","commit",commit],MAX_BLOB)
    if hashlib.sha1(b"commit "+str(len(commit_data)).encode()+b"\0"+commit_data).hexdigest() != commit:
        raise CheckoutError("PIN_HASH_MISMATCH")
    first_line = commit_data.split(b"\n",1)[0].decode("ascii",errors="replace")
    if not first_line.startswith("tree ") or not OID.fullmatch(first_line[5:]):
        raise CheckoutError("INVALID_TREE")
    parsed = []
    paths = set()
    tree_bytes = 0

    def walk_tree(tree_oid, prefix="", depth=0):
        nonlocal tree_bytes
        if depth > 16 or len(paths) > MAX_FILES * 2:
            raise CheckoutError("TREE_LIMIT")
        raw = read(["cat-file","tree",tree_oid],MAX_TREE-tree_bytes)
        tree_bytes += len(raw)
        if hashlib.sha1(b"tree "+str(len(raw)).encode()+b"\0"+raw).hexdigest() != tree_oid:
            raise CheckoutError("TREE_HASH_MISMATCH")
        at = 0
        while at < len(raw):
            split = raw.find(b" ",at)
            nul = raw.find(b"\0",split+1) if split>=0 else -1
            if split<0 or nul<0 or nul+21>len(raw):
                raise CheckoutError("INVALID_TREE")
            try:
                mode=raw[at:split].decode("ascii")
                name=raw[split+1:nul].decode("ascii")
            except UnicodeError as exc:
                raise CheckoutError("INVALID_TREE") from exc
            oid=raw[nul+1:nul+21].hex()
            at=nul+21
            if len(_parts(name, source_tree=True))!=1:
                raise CheckoutError("UNSAFE_PATH")
            path=prefix+name
            _parts(path, source_tree=True)
            if path.casefold() in paths:
                raise CheckoutError("UNSAFE_TREE_ENTRY")
            paths.add(path.casefold())
            if len(paths) > MAX_FILES*2:
                raise CheckoutError("TREE_LIMIT")
            if mode=="40000":
                walk_tree(oid,path+"/",depth+1)
            elif mode in {"100644","100755"}:
                parsed.append((path,mode,oid))
                if len(parsed)>MAX_FILES:
                    raise CheckoutError("TREE_LIMIT")
            else:
                raise CheckoutError("UNSAFE_TREE_ENTRY")

    walk_tree(first_line[5:])
    if not parsed:
        raise CheckoutError("TREE_LIMIT")
    destination = Path(tempfile.mkdtemp(prefix="villa-source-",dir=work))
    total = 0
    digest = hashlib.sha256()
    manifest = {} if _include_manifest else None
    try:
        for path, mode, oid in parsed:
            size_raw = read(["cat-file","-s",oid],32).strip()
            if not size_raw.isdigit():
                raise CheckoutError("INVALID_BLOB_SIZE")
            size = int(size_raw)
            if size > MAX_BLOB or total + size > MAX_TOTAL:
                raise CheckoutError("SOURCE_LIMIT")
            data = read(["cat-file","blob",oid],size)
            if len(data) != size or hashlib.sha1(b"blob "+str(size).encode()+b"\0"+data).hexdigest() != oid:
                raise CheckoutError("BLOB_HASH_MISMATCH")
            target = destination.joinpath(*_parts(path, source_tree=True))
            target.parent.mkdir(parents=True,exist_ok=True)
            with target.open("xb") as stream:
                stream.write(data)
            # Source stage remains non-executable. Preserve original mode only
            # in measured inventory, never auto-execute checkout content.
            target.chmod(0o600)
            digest.update((path+"\0"+mode+"\0"+oid+"\n").encode("ascii"))
            if manifest is not None:
                # Bind only bytes already verified against the pinned Git object.
                manifest[path] = (size, hashlib.sha256(data).hexdigest())
            total += size
        result = {"status":"OK", "repository":repository, "commit":commit, "tree":first_line[5:], "workspace":str(destination),
                  "files":len(parsed), "bytes":total, "inventory_sha256":digest.hexdigest(),
                  "network_fetch_performed":False, "source_executed":False, "release_ready":False}
        # Internal operator audit pipeline only. CLI and reports never expose paths
        # and per-file hashes from the manifest.
        if manifest is not None:
            result["_manifest"] = manifest
        return result
    except BaseException:
        shutil.rmtree(destination)
        raise


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--registry", required=True)
    parser.add_argument("--mirror-root", required=True)
    parser.add_argument("--workspace-root", required=True)
    parser.add_argument("repository")
    args = parser.parse_args()
    try:
        report = snapshot(args.registry,args.mirror_root,args.workspace_root,args.repository)
    except CheckoutError as exc:
        print(json.dumps({"status":"BLOCKED","reason":str(exc),"release_ready":False}))
        return 2
    print(json.dumps(report,sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
