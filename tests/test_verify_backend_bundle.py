import hashlib
import json
from pathlib import Path
import tempfile
import unittest
from zipfile import ZipFile, ZipInfo

from scripts.build_backend_bundle import FILES
from scripts.verify_backend_bundle import inspect_bundle, MAX_BYTES


class VerifyBundleTests(unittest.TestCase):
    revision = 'ab' * 20

    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.path = Path(temp.name) / 'site.zip'

    def fixture(self, *, extra='', drop='', revision=None, mode=0o100644):
        manifest = {'commit': revision or self.revision, 'files': sorted(FILES)}
        entries = [('manifest.json', json.dumps(manifest))]
        entries += [('site/' + p, 'content') for p in FILES if p != drop]
        if extra:
            entries.append((extra, 'extra'))
        with ZipFile(self.path, 'w') as archive:
            for name, value in entries:
                entry = ZipInfo(name)
                entry.create_system = 3
                entry.external_attr = (mode if name != 'manifest.json' else 0o100644) << 16
                archive.writestr(entry, value)
        return hashlib.sha256(self.path.read_bytes()).hexdigest()

    def test_exact_package_only(self):
        sha = self.fixture()
        self.assertEqual(inspect_bundle(self.path, sha, self.revision), sha)
        for expected in ('bad', '0' * 64):
            with self.subTest(expected=expected), self.assertRaises(ValueError):
                inspect_bundle(self.path, expected, self.revision)
        with self.assertRaises(ValueError):
            inspect_bundle(self.path, sha, 'cc' * 20)

    def test_refuse_inventory_drift_and_nonregular_entries(self):
        for kwargs in ({'extra': 'notes.txt'}, {'drop': 'index.php'}, {'mode': 0o120777}):
            with self.subTest(kwargs=kwargs), self.assertRaises(ValueError):
                inspect_bundle(self.path, self.fixture(**kwargs), self.revision)

    def test_refuse_oversize_input(self):
        self.path.write_bytes(b'0' * (MAX_BYTES + 1))
        with self.assertRaisesRegex(ValueError, '4 MiB'):
            inspect_bundle(self.path, '0' * 64, self.revision)
