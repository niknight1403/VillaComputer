"""Real Git fixture: no network or fake checkout success."""
import json
import os
from pathlib import Path
import shutil
import subprocess
import tempfile
import unittest

try:
    from worker.repository_checkout import CheckoutError, snapshot
except ImportError:
    from repository_checkout import CheckoutError, snapshot


@unittest.skipUnless(os.name == "posix" and shutil.which("git"), "requires POSIX Git")
class RepositoryCheckoutTest(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        self.source = self.root / "source"
        self.source.mkdir()
        self.mirrors = self.root / "mirrors"
        self.mirrors.mkdir(mode=0o700)
        self.work = self.root / "work"
        self.work.mkdir(mode=0o700)
        self.registry = self.root / "registry.json"
        self.git("init", "-q")
        self.git("config", "user.email", "fixture@example.invalid")
        self.git("config", "user.name", "Local Test Fixture")
        self.git("config", "commit.gpgsign", "false")
        (self.source / "main.py").write_text("answer = 42\n")
        (self.source / "nested").mkdir()
        (self.source / "nested" / "empty.txt").touch()
        self.git("add", ".")
        self.git("commit", "-qm", "known source")
        self.pin = self.git("rev-parse", "HEAD").strip()
        self.replicate()
        self.authorize(self.pin)

    def git(self, *args):
        return subprocess.check_output(["git", "-C", str(self.source), *args],
            text=True, stderr=subprocess.PIPE, timeout=15)

    def replicate(self):
        self.mirror = self.mirrors / "fixture.git"
        if self.mirror.exists():
            shutil.rmtree(self.mirror)
        subprocess.run(["git","clone","--bare","--no-hardlinks",str(self.source),str(self.mirror)],
            check=True,capture_output=True,timeout=15)

    def authorize(self, oid, repo="owner/fixture", relative="fixture.git"):
        self.registry.write_text(json.dumps({"version":1,"repositories":{repo:{"mirror":relative,"commit":oid}}}))
        self.registry.chmod(0o600)

    def stage(self, name="owner/fixture"):
        return snapshot(self.registry,self.mirrors,self.work,name)

    def test_exact_pinned_objects_and_private_isolated_snapshot(self):
        # The mutable source HEAD advances; the authorized pin does not.
        (self.source/"main.py").write_text("answer = 7\n")
        self.git("add",".")
        self.git("commit","-qm","later commit")
        self.replicate()
        first = self.stage()
        second = self.stage()
        self.assertEqual(first["commit"],self.pin)
        self.assertEqual(first["files"],2)
        self.assertEqual(first["inventory_sha256"],second["inventory_sha256"])
        self.assertNotEqual(first["workspace"],second["workspace"])
        self.assertEqual((Path(first["workspace"])/"main.py").read_text(),"answer = 42\n")
        self.assertEqual((Path(first["workspace"])/"nested"/"empty.txt").read_bytes(),b"")
        self.assertEqual((Path(first["workspace"])/"main.py").stat().st_mode & 0o777,0o600)
        self.assertFalse((Path(first["workspace"])/".git").exists())
        self.assertFalse(first["network_fetch_performed"])
        self.assertFalse(first["source_executed"])
        self.assertFalse(first["release_ready"])

    def test_unauthorized_and_invalid_pin_do_not_stage(self):
        with self.assertRaisesRegex(CheckoutError,"REPOSITORY_NOT_AUTHORIZED"):
            self.stage("other/fixture")
        self.authorize("main")
        with self.assertRaisesRegex(CheckoutError,"INVALID_REGISTRY"):
            self.stage()
        self.authorize("0"*40)
        with self.assertRaises(CheckoutError):
            self.stage()
        self.assertEqual(list(self.work.iterdir()),[])

    def test_symlink_tree_refused_before_writing(self):
        (self.source/"escape").symlink_to("/etc/passwd")
        self.git("add",".")
        self.git("commit","-qm","unsafe entry")
        self.replicate()
        self.authorize(self.git("rev-parse","HEAD").strip())
        with self.assertRaisesRegex(CheckoutError,"UNSAFE_TREE_ENTRY"):
            self.stage()
        self.assertEqual(list(self.work.iterdir()),[])

    def test_unsafe_registry_and_mirror_layout_refused(self):
        self.registry.chmod(0o644)
        with self.assertRaisesRegex(CheckoutError,"PRIVATE_REGISTRY_REQUIRED"):
            self.stage()
        self.authorize(self.pin,relative="../fixture")
        with self.assertRaisesRegex(CheckoutError,"UNSAFE_PATH"):
            self.stage()
        self.authorize(self.pin)
        (self.mirror/"objects"/"info"/"alternates").write_text("/etc/forbidden")
        with self.assertRaisesRegex(CheckoutError,"UNSUPPORTED_MIRROR_LAYOUT"):
            self.stage()
        self.assertEqual(list(self.work.iterdir()),[])

    def test_source_limit_fails_and_removes_partial_workspace(self):
        (self.source/"oversize.bin").write_bytes(b"x"*(4*1024*1024+1))
        self.git("add",".")
        self.git("commit","-qm","oversize")
        self.replicate()
        self.authorize(self.git("rev-parse","HEAD").strip())
        with self.assertRaisesRegex(CheckoutError,"SOURCE_LIMIT"):
            self.stage()
        self.assertEqual(list(self.work.iterdir()),[])


if __name__ == "__main__":
    unittest.main()
