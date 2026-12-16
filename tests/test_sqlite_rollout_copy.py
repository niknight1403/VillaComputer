from contextlib import closing
from pathlib import Path
import sqlite3
import tempfile
import unittest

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
