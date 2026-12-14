import subprocess
import sys
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from zipfile import ZipFile

from scripts.build_worker import build


class WorkerBundleTest(unittest.TestCase):
    def test_isolated_portable_worker(self):
        with TemporaryDirectory() as directory:
            first, second = (Path(directory) / name for name in ('one.pyz', 'two.pyz'))
            build(first)
            build(second)
            self.assertEqual(first.read_bytes(), second.read_bytes())
            with self.assertRaises(FileExistsError):
                build(first)
            with ZipFile(first) as archive:
                self.assertCountEqual(archive.namelist(), [
                    '__main__.py', 'experiential.py', 'optimization.py', 'route_metrics.py'])
            run = subprocess.run([sys.executable, '-I', first, '--help'], cwd=directory,
                                 capture_output=True, check=True, text=True, timeout=10)
            self.assertIn('--enroll', run.stdout)
