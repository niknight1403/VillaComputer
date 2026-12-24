import hashlib
import subprocess
import sys
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from zipfile import ZipFile

from scripts.build_worker import build, MODULES
from scripts.verify_worker_bundle import MAX_WORKER_BYTES, verify_worker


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
                    '__main__.py', 'experiential.py', 'optimization.py', 'route_metrics.py',
                    'free_routes.py', 'tool_runtime.py', 'tool_forge.py', 'mesh_router.py',
                    'sandbox_runner.py'])
            run = subprocess.run([sys.executable, '-I', first, '--help'], cwd=directory,
                                 capture_output=True, check=True, text=True, timeout=10)
            self.assertIn('--enroll', run.stdout)

    def git(self, repo, *args):
        return subprocess.check_output(['git', '-C', str(repo), '-c', 'user.name=Fixture',
                                        '-c', 'user.email=fixture@example.invalid', *args],
                                       text=True, timeout=10).strip()

    def commit_worker(self, repo):
        self.git(repo, 'add', 'worker')
        self.git(repo, 'commit', '-qm', 'Fixture')
        return self.git(repo, 'rev-parse', 'HEAD')

    def test_worker_bundle_uses_exact_commit_not_dirty_worktree(self):
        with TemporaryDirectory() as directory:
            repo = Path(directory)
            self.git(repo, 'init', '-q')
            source = repo / 'worker'
            source.mkdir()
            for module in MODULES:
                (source / f'{module}.py').write_text(f'# committed {module}\n')
            base = self.commit_worker(repo)
            (source / 'worker.py').write_text('# unrelated worktree change\n')
            dest = repo / 'worker.pyz'
            build(dest, repo=repo, revision=base)
            with ZipFile(dest) as archive:
                self.assertEqual(archive.read('__main__.py'), b'# committed worker\n')
                self.assertEqual(archive.read('route_metrics.py'), b'# committed route_metrics\n')

    def test_worker_bundle_fails_without_partial_output_for_missing_or_symlink_blob(self):
        with TemporaryDirectory() as directory:
            repo = Path(directory)
            self.git(repo, 'init', '-q')
            source = repo / 'worker'
            source.mkdir()
            for module in MODULES[:-1]:
                (source / f'{module}.py').write_text('# synthetic fixture\n')
            missing = self.commit_worker(repo)
            (source / f'{MODULES[-1]}.py').symlink_to('worker.py')
            symlink = self.commit_worker(repo)
            dest = repo / 'worker.pyz'
            for revision in (missing, symlink):
                with self.subTest(revision=revision), self.assertRaises(ValueError):
                    build(dest, repo=repo, revision=revision)
                self.assertFalse(dest.exists())
                self.assertEqual(list(repo.glob('.vc-worker-*')), [])

    def test_verify_worker_rejects_different_bundle_even_with_matching_digest(self):
        with TemporaryDirectory() as directory:
            repo = Path(directory)
            self.git(repo, 'init', '-q')
            source = repo / 'worker'
            source.mkdir()
            for module in MODULES:
                (source / f'{module}.py').write_text(f'# committed {module}\n')
            base = self.commit_worker(repo)
            dest = repo / 'worker.pyz'
            build(dest, repo=repo, revision=base)
            expected = hashlib.sha256(dest.read_bytes()).hexdigest()
            (source / 'worker.py').write_text('# unrelated worktree change\n')
            self.assertEqual(verify_worker(dest, expected, repo, base), expected)
            with self.assertRaisesRegex(ValueError, 'Prüfsumme'):
                verify_worker(dest, '0' * 64, repo, base)
            different = self.commit_worker(repo)
            other = repo / 'other.pyz'
            build(other, repo=repo, revision=different)
            own_digest = hashlib.sha256(other.read_bytes()).hexdigest()
            with self.assertRaisesRegex(ValueError, 'bytegenau'):
                verify_worker(other, own_digest, repo, base)

    def test_verify_worker_declines_oversize_before_git_lookup(self):
        with TemporaryDirectory() as directory:
            repo = Path(directory)
            dest = repo / 'oversize.pyz'
            dest.write_bytes(b'0' * (MAX_WORKER_BYTES + 1))
            with self.assertRaisesRegex(ValueError, '1 MiB'):
                verify_worker(dest, '0' * 64, repo, 'a' * 40)
