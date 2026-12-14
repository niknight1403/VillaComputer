from contextlib import closing
from pathlib import Path
import sqlite3
import tempfile
import unittest

from scripts.sqlite_rollout_copy import checked_copy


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
