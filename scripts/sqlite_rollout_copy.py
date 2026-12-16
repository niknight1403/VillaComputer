#!/usr/bin/env python3
"""Create or rehearse a SQLite backup without overwriting an existing database."""
import argparse
from contextlib import closing
import hashlib
import hmac
import os
from pathlib import Path
import sqlite3
import sys
import tempfile
import time


def digest(path):
    with path.open("rb") as source:
        return hashlib.file_digest(source, "sha256").hexdigest()


def verified(path):
    with closing(sqlite3.connect(path.as_uri() + "?mode=ro&immutable=1", uri=True)) as db:
        if db.execute("PRAGMA integrity_check").fetchall() != [("ok",)]:
            raise ValueError("SQLite integrity check failed")


SIDECAR_SUFFIXES = ("-journal", "-wal", "-shm")


def has_sidecar(path):
    for suffix in SIDECAR_SUFFIXES:
        sidecar = Path(str(path) + suffix)
        if sidecar.exists() or sidecar.is_symlink():
            return True
    return False


def require_standalone(path):
    # SQLite's file header read/write versions are both 1 for a rollback-mode
    # snapshot. An immutable connection deliberately ignores a live WAL.
    with path.open("rb") as stream:
        header = stream.read(20)
    if header[18:20] != b"\x01\x01":
        raise ValueError("restore requires a standalone SQLite backup, not a WAL database")


def checked_copy(source, destination, web_root, expected=None):
    if source.is_symlink() or not source.is_file():
        raise ValueError("source must be an existing regular database file, not a symlink")
    source = source.resolve(strict=True)
    web_root = web_root.resolve(strict=True)
    if not web_root.is_dir():
        raise ValueError("web root must be a directory")
    folder = destination.parent.resolve(strict=True)
    destination = folder / destination.name
    if destination == web_root or web_root in destination.parents:
        raise ValueError("destination must be outside the web root")
    if folder.stat().st_mode & 0o077:
        raise ValueError("destination directory must be private (mode 0700)")
    if destination.exists() or destination.is_symlink():
        raise FileExistsError("destination already exists; choose a fresh path")
    if has_sidecar(destination):
        raise FileExistsError("destination has an existing SQLite sidecar; choose a fresh path")
    if expected is not None and (len(expected) != 64 or
                                any(c not in "0123456789abcdef" for c in expected)):
        raise ValueError("expected SHA-256 must be 64 lowercase hexadecimal characters")
    if expected is not None and has_sidecar(source):
        raise ValueError("restore requires a standalone SQLite backup with no sidecars")
    fd, name = tempfile.mkstemp(prefix=".villa-copy-", suffix=".db", dir=folder)
    os.close(fd)
    temp = Path(name)
    try:
        if expected is None:
            deadline = time.monotonic() + 30

            def check_deadline(status, remaining, total):
                if time.monotonic() > deadline:
                    raise TimeoutError("SQLite backup did not finish in 30 seconds")

            with closing(sqlite3.connect(source.as_uri() + "?mode=ro", uri=True, timeout=2)) as src:
                with closing(sqlite3.connect(temp, timeout=2)) as out:
                    src.backup(out, pages=128, progress=check_deadline, sleep=0.1)
                    if out.execute("PRAGMA journal_mode=DELETE").fetchone()[0] != "delete":
                        raise ValueError("could not create a standalone SQLite backup")
        else:
            with source.open("rb") as src, temp.open("wb") as out:
                while data := src.read(1048576):
                    out.write(data)
        actual = digest(temp)
        if expected is not None and not hmac.compare_digest(actual, expected):
            raise ValueError("snapshot SHA-256 does not match")
        verified(temp)
        if expected is not None:
            require_standalone(temp)
            if has_sidecar(source):
                raise ValueError("restore requires a standalone SQLite backup with no sidecars")
        with temp.open("rb") as out:
            os.fsync(out.fileno())
        if has_sidecar(destination):
            raise FileExistsError("destination has an existing SQLite sidecar; choose a fresh path")
        os.link(temp, destination, follow_symlinks=False)
        return actual
    finally:
        temp.unlink(missing_ok=True)
        for suffix in SIDECAR_SUFFIXES:
            Path(str(temp) + suffix).unlink(missing_ok=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("source", type=Path)
    parser.add_argument("destination", type=Path)
    parser.add_argument("--web-root", type=Path, required=True)
    parser.add_argument("--restore-sha256", help="copy a verified backup to a new rehearsal-only path")
    opts = parser.parse_args()
    try:
        actual = checked_copy(opts.source, opts.destination, opts.web_root, opts.restore_sha256)
    except (OSError, sqlite3.Error, ValueError) as error:
        print(f"SQLite copy refused: {error}", file=sys.stderr)
        return 1
    print(f"SQLite integrity verified; SHA-256 {actual}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
