from pathlib import Path
import hashlib
import json
import subprocess
import tempfile
import unittest
from zipfile import ZipFile

from scripts.build_backend_bundle import build, FILES, SITE


class BundleTest(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.repo = self.root / 'repo'
        self.repo.mkdir()
        self.git('init', '-q')
        for path in FILES:
            file = self.repo / SITE / path
            file.parent.mkdir(parents=True, exist_ok=True)
            file.write_text('snapshot: ' + path + '\n')
        self.original = self.commit()

    def git(self, *args):
        return subprocess.check_output(
            ['git', '-C', str(self.repo), '-c', 'user.name=Test',
             '-c', 'user.email=test@example.invalid', *args], stderr=subprocess.PIPE,
        ).decode().strip()

    def commit(self):
        self.git('add', '.')
        self.git('commit', '-qm', 'Fixture')
        return self.git('rev-parse', 'HEAD')

    def test_exact_commit_reproducibility_and_clean_inventory(self):
        (self.repo / SITE / 'api.php').write_text('dirty override')
        (self.repo / SITE / 'private.db').write_text('untracked data')
        paths = [self.root / name for name in ('one.zip', 'two.zip')]
        for dest in paths:
            build(self.repo, self.original, dest)
        self.assertEqual(*(hashlib.sha256(p.read_bytes()).digest() for p in paths))
        with ZipFile(paths[0]) as bundle:
            self.assertIsNone(bundle.testzip())
            self.assertEqual(set(bundle.namelist()), {'manifest.json'} | {'site/' + p for p in FILES})
            self.assertEqual(json.loads(bundle.read('manifest.json'))['commit'], self.original)
            self.assertEqual(bundle.read('site/api.php'), b'snapshot: api.php\n')

    def test_refuse_unknown_committed_path_and_missing_file(self):
        file = self.repo / SITE / 'unknown.conf'
        file.write_text('unexpected')
        dest = self.root / 'end.zip'
        with self.assertRaises(ValueError):
            build(self.repo, self.commit(), dest)
        file.unlink()
        (self.repo / SITE / 'api.php').unlink()
        with self.assertRaises(ValueError):
            build(self.repo, self.commit(), dest)
        self.assertFalse(dest.exists())

    def test_refuse_symbolic_link_abbreviation_and_overwrite(self):
        dest = self.root / 'keep.zip'
        dest.write_bytes(b'preserve')
        with self.assertRaises(FileExistsError):
            build(self.repo, self.original, dest)
        self.assertEqual(dest.read_bytes(), b'preserve')
        with self.assertRaises(ValueError):
            build(self.repo, 'HEAD', dest)
        path = self.repo / SITE / 'api.php'
        path.unlink()
        path.symlink_to('index.php')
        with self.assertRaises(ValueError):
            build(self.repo, self.commit(), self.root / 'refused.zip')
