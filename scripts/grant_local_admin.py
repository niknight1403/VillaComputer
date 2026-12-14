#!/usr/bin/env python3
"""Host-only VillaComputer account promotion; never expose this tool via HTTP."""
import argparse
from contextlib import closing
from pathlib import Path
import re
import sqlite3
import sys

if __package__:
    from .sqlite_rollout_copy import checked_copy
else:
    from sqlite_rollout_copy import checked_copy


def grant(db_path, account_id, username, backup=None, web_root=None):
    if account_id < 1 or not re.fullmatch(r"[A-Za-z0-9_.-]{3,64}", username):
        raise ValueError("A positive account ID and an exact VillaComputer username are required.")
    if db_path.is_symlink() or not db_path.is_file():
        raise ValueError("An existing account database (regular file) is required.")
    resolved = db_path.resolve(strict=True)

    def role(db):
        row = db.execute("SELECT username, role FROM users WHERE id = ?", (account_id,)).fetchone()
        if row is None or row[0] != username or row[1] not in ("operator", "admin"):
            raise ValueError("No matching account ID/username with a recognized role; no account changed.")
        return row[1]

    with closing(sqlite3.connect(resolved.as_uri() + "?mode=ro", uri=True, timeout=5)) as db:
        initial = role(db)
    if backup is None or initial == "admin":
        return {"role": initial, "changed": False}
    if web_root is None:
        raise ValueError("An actual web root is required to validate the private backup location.")
    sha = checked_copy(resolved, backup, web_root)
    with closing(sqlite3.connect(resolved.as_uri() + "?mode=rw", uri=True, timeout=5)) as db, db:
        db.execute("BEGIN IMMEDIATE")
        if role(db) != "operator":
            raise ValueError("Account state changed during preparation; no account changed.")
        db.execute("UPDATE users SET role='admin' WHERE id = ?", (account_id,))
        count = db.execute("DELETE FROM auth_tokens_secure WHERE user_id = ?", (account_id,)).rowcount
        if db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='auth_tokens'").fetchone():
            count += db.execute("DELETE FROM auth_tokens WHERE user_id = ?", (account_id,)).rowcount
    return {"role": "admin", "changed": True, "revoked_sessions": count, "backup_sha256": sha}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("database", type=Path)
    parser.add_argument("--account-id", type=int, required=True)
    parser.add_argument("--username", required=True)
    parser.add_argument("--apply", action="store_true", help="explicitly promote the verified existing account")
    parser.add_argument("--backup", type=Path)
    parser.add_argument("--web-root", type=Path)
    args = parser.parse_args()
    if args.apply != bool(args.backup and args.web_root) or not args.apply and (args.backup or args.web_root):
        parser.error("--apply requires both --backup and --web-root; omit all three for read-only inspection")
    try:
        result = grant(args.database, args.account_id, args.username, args.backup, args.web_root)
    except (OSError, sqlite3.Error, ValueError) as error:
        print(f"Account operation refused: {error}", file=sys.stderr)
        return 1
    print(f"{args.username}: {result}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
