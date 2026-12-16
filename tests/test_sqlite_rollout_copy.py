from contextlib import closing
import os
from pathlib import Path
import stat
import sqlite3
import tempfile
import unittest
from unittest.mock import patch

from scripts.sqlite_rollout_copy import checked_copy, digest


class RolloutCopyTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        root = Path(self.temp.name)
        self.web = root / "site"
        self.private = root / "private"
        self.web.mkdir()
        self.private.mkdir(mode=0o700)
        self.source = self.private / "running.db"
        self.snapshot = self.private / "snapshot.db"
        self.restore = self.private / "fresh-restore.db"

    def test_committed_wal_rows_survive_backup_and_independent_restore(self):
        with closing(sqlite3.connect(self.source)) as db:
            db.execute("PRAGMA journal_mode=WAL")
            db.execute("PRAGMA wal_autocheckpoint=0")
            db.execute("CREATE TABLE jobs (id TEXT PRIMARY KEY)")
            db.execute("INSERT INTO jobs VALUES ('wal-only')")
            db.commit()
            self.assertGreater(Path(str(self.source) + "-wal").stat().st_size, 0)
            sha = checked_copy(self.source, self.snapshot, self.web)
            self.assertEqual(self.snapshot.stat().st_mode & 0o777, 0o600)
            self.assertEqual(checked_copy(self.snapshot, self.restore, self.web, sha), sha)
            with closing(sqlite3.connect(self.restore)) as restored:
                self.assertEqual(restored.execute("SELECT id FROM jobs").fetchall(), [("wal-only",)])
                restored.execute("INSERT INTO jobs VALUES ('restore-only')")
                restored.commit()
            self.assertEqual(db.execute("SELECT id FROM jobs").fetchall(), [("wal-only",)])

    def test_no_overwrite_public_path_corrupt_file_or_wrong_checksum(self):
        self.source.write_bytes(b"not SQLite")
        self.snapshot.write_bytes(b"preserve")
        with self.assertRaises(FileExistsError):
            checked_copy(self.source, self.snapshot, self.web)
        self.assertEqual(self.snapshot.read_bytes(), b"preserve")
        with self.assertRaises(ValueError):
            checked_copy(self.source, self.web / "backup.db", self.web)
        with self.assertRaises(ValueError):
            checked_copy(self.source, self.restore, self.web, "0" * 64)
        with self.assertRaises(sqlite3.Error):
            checked_copy(self.source, self.restore, self.web)
        self.assertFalse(self.restore.exists())
        self.assertEqual(list(self.private.glob(".villa-copy-*")), [])

    def test_hash_of_live_wal_main_file_is_not_a_complete_backup(self):
        with closing(sqlite3.connect(self.source)) as db:
            db.execute("PRAGMA journal_mode=WAL")
            db.execute("PRAGMA wal_autocheckpoint=0")
            db.execute("CREATE TABLE jobs (id TEXT PRIMARY KEY)")
            db.execute("INSERT INTO jobs VALUES ('checkpointed')")
            db.commit()
            self.assertEqual(db.execute("PRAGMA wal_checkpoint(TRUNCATE)").fetchone()[0], 0)
            db.execute("INSERT INTO jobs VALUES ('committed-in-wal')")
            db.commit()
            # The main file alone is structurally healthy and can be hashed,
            # but a restored main-file-only copy would lose a committed row.
            incomplete = self.private / "main-file-only.db"
            incomplete.write_bytes(self.source.read_bytes())
            with closing(sqlite3.connect(incomplete.as_uri()+"?mode=ro&immutable=1", uri=True)) as raw:
                self.assertEqual(raw.execute("PRAGMA integrity_check").fetchall(), [("ok",)])
                self.assertEqual(raw.execute("SELECT id FROM jobs").fetchall(), [("checkpointed",)])
            for candidate in (incomplete, self.source):
                with self.subTest(candidate=candidate.name), self.assertRaisesRegex(ValueError, "standalone"):
                    checked_copy(candidate, self.restore, self.web, digest(candidate))
                self.assertFalse(self.restore.exists())
            self.assertEqual(db.execute("SELECT count(*) FROM jobs").fetchone()[0], 2)

    def test_refuses_sidecar_at_new_destination_without_touching_it(self):
        with closing(sqlite3.connect(self.source)) as db:
            db.execute("CREATE TABLE jobs (id TEXT PRIMARY KEY)")
        sha = checked_copy(self.source, self.snapshot, self.web)
        sidecar = Path(str(self.restore) + "-journal")
        sidecar.write_bytes(b"keep existing sidecar")
        with self.assertRaisesRegex(FileExistsError, "sidecar"):
            checked_copy(self.snapshot, self.restore, self.web, sha)
        self.assertEqual(sidecar.read_bytes(), b"keep existing sidecar")
        self.assertFalse(self.restore.exists())

    def test_expiring_app_sessions_changes_only_the_fresh_restore(self):
        with closing(sqlite3.connect(self.source)) as db:
            db.executescript("""
                CREATE TABLE users (id INTEGER PRIMARY KEY, name TEXT);
                INSERT INTO users VALUES (1, 'fixture');
                CREATE TABLE auth_tokens_secure (token_hash TEXT);
                INSERT INTO auth_tokens_secure VALUES ('fixture-hash');
                CREATE TABLE auth_tokens (token TEXT);
                INSERT INTO auth_tokens VALUES ('fixture-legacy');
            """)
        sha = checked_copy(self.source, self.snapshot, self.web)
        restored_sha = checked_copy(self.snapshot, self.restore, self.web, sha, expire_sessions=True)
        self.assertNotEqual(restored_sha, sha)
        self.assertEqual(restored_sha, digest(self.restore))
        self.assertEqual(digest(self.snapshot), sha)
        for file in (self.source, self.snapshot, self.restore):
            with closing(sqlite3.connect(file)) as db:
                expected = 0 if file == self.restore else 1
                self.assertEqual(db.execute("SELECT count(*) FROM auth_tokens_secure").fetchone()[0], expected)
                self.assertEqual(db.execute("SELECT count(*) FROM auth_tokens").fetchone()[0], expected)
                self.assertEqual(db.execute("SELECT name FROM users").fetchall(), [("fixture",)])

    def test_session_expiry_requires_verified_restore_and_known_schema(self):
        with closing(sqlite3.connect(self.source)) as db:
            db.execute("CREATE TABLE unrelated (id INTEGER PRIMARY KEY)")
        with self.assertRaisesRegex(ValueError, "verified restore"):
            checked_copy(self.source, self.restore, self.web, expire_sessions=True)
        sha = checked_copy(self.source, self.snapshot, self.web)
        with self.assertRaisesRegex(ValueError, "unrecognized"):
            checked_copy(self.snapshot, self.restore, self.web, sha, expire_sessions=True)
        self.assertFalse(self.restore.exists())
        self.assertEqual(digest(self.snapshot), sha)

    def test_session_expiry_does_not_run_unexpected_table_triggers(self):
        with closing(sqlite3.connect(self.source)) as db:
            db.executescript("""
                CREATE TABLE auth_tokens_secure (token_hash TEXT);
                CREATE TABLE unrelated (id INTEGER PRIMARY KEY);
                CREATE TRIGGER unexpected AFTER DELETE ON auth_tokens_secure
                    BEGIN DELETE FROM unrelated; END;
            """)
        sha = checked_copy(self.source, self.snapshot, self.web)
        with self.assertRaisesRegex(ValueError, "unexpected trigger"):
            checked_copy(self.snapshot, self.restore, self.web, sha, expire_sessions=True)
        self.assertFalse(self.restore.exists())
        self.assertEqual(digest(self.snapshot), sha)

    def test_backup_syncs_file_then_final_directory_before_reporting_success(self):
        with closing(sqlite3.connect(self.source)) as db:
            db.execute("CREATE TABLE jobs (id TEXT PRIMARY KEY)")
        operations = []
        real_fsync = os.fsync

        def observe(fd):
            if stat.S_ISDIR(os.fstat(fd).st_mode):
                self.assertTrue(self.snapshot.is_file())
                self.assertEqual(list(self.private.glob(".villa-copy-*")), [])
                operations.append("directory")
            else:
                self.assertFalse(self.snapshot.exists())
                operations.append("file")
            return real_fsync(fd)

        with patch("scripts.sqlite_rollout_copy.os.fsync", side_effect=observe):
            sha = checked_copy(self.source, self.snapshot, self.web)
        self.assertEqual(operations, ["file", "directory"])
        self.assertEqual(sha, digest(self.snapshot))

    def test_directory_sync_failure_leaves_verified_copy_without_returning_success(self):
        with closing(sqlite3.connect(self.source)) as db:
            db.executescript("CREATE TABLE jobs (id TEXT); INSERT INTO jobs VALUES ('kept');")
        original_sha = digest(self.source)
        real_fsync = os.fsync

        def fail_directory(fd):
            if stat.S_ISDIR(os.fstat(fd).st_mode):
                raise OSError("synthetic directory sync failure")
            return real_fsync(fd)

        with patch("scripts.sqlite_rollout_copy.os.fsync", side_effect=fail_directory):
            with self.assertRaisesRegex(OSError, "directory durability could not be confirmed"):
                checked_copy(self.source, self.snapshot, self.web)
        self.assertEqual(digest(self.source), original_sha)
        self.assertEqual(list(self.private.glob(".villa-copy-*")), [])
        with closing(sqlite3.connect(self.snapshot)) as db:
            self.assertEqual(db.execute("SELECT id FROM jobs").fetchall(), [("kept",)])
        with self.assertRaises(FileExistsError):
            checked_copy(self.source, self.snapshot, self.web)
