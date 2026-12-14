from contextlib import closing
from pathlib import Path
import sqlite3
import tempfile
import unittest

from scripts.grant_local_admin import grant


class GrantTest(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        base = Path(tmp.name)
        self.web = base / "site"
        self.web.mkdir()
        vault = base / "vault"
        vault.mkdir(mode=0o700)
        self.db = vault / "active.db"
        self.copy = vault / "previous.db"
        with closing(sqlite3.connect(self.db)) as db:
            db.executescript("""
                CREATE TABLE users (id INTEGER PRIMARY KEY, username TEXT COLLATE NOCASE UNIQUE, role TEXT);
                INSERT INTO users VALUES (1,'niknight1403','operator'), (2,'different','operator');
                CREATE TABLE auth_tokens_secure (user_id INTEGER);
                INSERT INTO auth_tokens_secure VALUES (1),(2);
                CREATE TABLE auth_tokens (user_id INTEGER);
                INSERT INTO auth_tokens VALUES (1),(2);
            """)

    def test_exact_identity_and_no_write_in_inspection(self):
        self.assertEqual(grant(self.db, 1, "niknight1403"), {"role": "operator", "changed": False})
        for i, label in ((1, "Niknight1403"), (2, "niknight1403"), (3, "niknight1403")):
            with self.assertRaises(ValueError):
                grant(self.db, i, label, self.copy, self.web)
        self.assertFalse(self.copy.exists())

    def test_backup_revoke_and_preserve_unrelated_account(self):
        result = grant(self.db, 1, "niknight1403", self.copy, self.web)
        self.assertEqual(result["revoked_sessions"], 2)
        with closing(sqlite3.connect(self.db)) as db:
            self.assertEqual(db.execute("SELECT role FROM users ORDER BY id").fetchall(),
                             [("admin",), ("operator",)])
            for table in ("auth_tokens", "auth_tokens_secure"):
                self.assertEqual(db.execute("SELECT user_id FROM " + table).fetchall(), [(2,)])
        with closing(sqlite3.connect(self.copy)) as db:
            self.assertEqual(db.execute("SELECT role FROM users WHERE id=1").fetchone(), ("operator",))
        self.assertFalse(grant(self.db, 1, "niknight1403", self.copy, self.web)["changed"])

    def test_backup_failure_prevents_promotion(self):
        with self.assertRaises(ValueError):
            grant(self.db, 1, "niknight1403", self.web / "exposed.db", self.web)
        self.assertEqual(grant(self.db, 1, "niknight1403")["role"], "operator")
