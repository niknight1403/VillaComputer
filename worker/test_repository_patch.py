import base64
import hashlib
import json
import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

try:
    from worker import repository_patch as repair
    from worker import test_repository_audit as fixtures
except ImportError:
    import repository_patch as repair
    import test_repository_audit as fixtures

BAD=b'bad syntax : =\n'
GOOD=b'raise RuntimeError("must never execute")\n'


def manifest(path,repo='owner/fixture',pin='a'*40,source='main.py',original=BAD,replacement=GOOD):
    path.write_text(json.dumps({'repository':repo,'commit':pin,'path':source,
        'original_sha256':hashlib.sha256(original).hexdigest(),
        'replacement_b64':base64.b64encode(replacement).decode()}))
    path.chmod(0o600)


class PatchControls(unittest.TestCase):
    def test_manifest_validation_and_opt_in(self):
        with tempfile.TemporaryDirectory() as temp:
            path=Path(temp,'patch.json')
            manifest(path)
            _,parts,data=repair._read_manifest(path)
            self.assertEqual(parts,['main.py'])
            self.assertEqual(data,GOOD)
            for name in ('../escape.py','.hidden.py','vendor/a.py','x.txt','/tmp/x.py'):
                manifest(path,source=name)
                with self.assertRaises((ValueError,RuntimeError)): repair._read_manifest(path)
            manifest(path)
            path.chmod(0o644)
            with self.assertRaises(ValueError): repair._read_manifest(path)
            with patch.dict(os.environ,{'VC_REPOSITORY_PATCH_ENABLE':'0'}), patch.object(repair.checkout,'snapshot') as stage:
                self.assertEqual(repair.repair(path,None,None,None)['reason'],'BLOCKED_OPT_IN')
                stage.assert_not_called()

    def test_replace_hash_bound_existing_file_no_symlink(self):
        with tempfile.TemporaryDirectory() as temp:
            root=Path(temp)
            source=root/'main.py'
            source.write_bytes(BAD)
            with self.assertRaises(ValueError): repair._replace(root,['main.py'],'0'*64,GOOD)
            self.assertEqual(source.read_bytes(),BAD)
            repair._replace(root,['main.py'],hashlib.sha256(BAD).hexdigest(),GOOD)
            self.assertEqual(source.read_bytes(),GOOD)
            link=root/'alias.py'
            link.symlink_to(source)
            with self.assertRaises(OSError): repair._replace(root,['alias.py'],hashlib.sha256(GOOD).hexdigest(),BAD)
            self.assertEqual(source.read_bytes(),GOOD)

    @unittest.skipUnless(os.environ.get('VC_TEST_NATIVE_SANDBOX')=='1','strict native acceptance only')
    def test_native_pinned_defect_repair_and_negative_controls(self):
        fixture=fixtures.PinnedRepositoryAuditTest()
        self.addCleanup(fixture.doCleanups)
        fixture.setUp()
        fixture.authorize(fixture.bad_pin)
        path=fixture.root/'patch.json'
        manifest(path,pin=fixture.bad_pin)
        with patch.dict(os.environ,{'VC_SANDBOX_ENABLE':'1','VC_REPOSITORY_PATCH_ENABLE':'1'}):
            def run():
                report=repair.repair(path,fixture.registry,fixture.mirrors,fixture.work)
                self.assertEqual(list(fixture.work.iterdir()),[])
                self.assertNotIn(str(fixture.root),json.dumps(report))
                return report
            result=run()
            self.assertEqual(result['status'],'OK',result)
            self.assertTrue(result['before_defect_verified'])
            self.assertTrue(result['after_syntax_verified'])
            self.assertNotEqual(result['before_sha256'],result['after_sha256'])
            self.assertFalse(result['release_ready'])
            manifest(path,pin=fixture.bad_pin,original=b'unrelated')
            self.assertEqual(run()['reason'],'PIN_OR_SOURCE_MISMATCH')
            manifest(path,pin=fixture.bad_pin,replacement=b'broken : :=\n')
            self.assertEqual(run()['reason'],'AFTER_SYNTAX_NOT_VERIFIED')
            fixture.authorize(fixture.pin)
            manifest(path,pin=fixture.pin,original=b'raise RuntimeError("must not execute")\n')
            self.assertEqual(run()['reason'],'BEFORE_SYNTAX_DEFECT_NOT_VERIFIED')
