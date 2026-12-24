import base64
import hashlib
import json
import os
from pathlib import Path
import subprocess
import tempfile
import unittest
from unittest.mock import patch
try:
    from worker import forge_repair_proof as proof, sandbox_runner as sandbox, repository_checkout as checkout
except ImportError:
    import forge_repair_proof as proof
    import sandbox_runner as sandbox
    import repository_checkout as checkout


class ForgeRepairControls(unittest.TestCase):
    def test_exact_patched_file_and_internal_only_profile(self):
        candidate=Path(__file__).with_name('tool_forge.py').read_bytes()
        self.assertEqual(hashlib.sha256(candidate).hexdigest(),sandbox.FORGE_SOURCE_NEW)
        self.assertEqual(hashlib.sha256(candidate.replace(b'MAX_DEPTH = 12\n',b'MAX_DEPTH = 8\n')).hexdigest(),sandbox.FORGE_SOURCE_OLD)
        with patch.dict(os.environ,{'VC_FORGE_REGRESSION_ENABLE':'0'}), patch.object(checkout,'snapshot') as stage:
            self.assertEqual(proof.verify(None,None,None,None)['reason'],'BLOCKED_OPT_IN')
            stage.assert_not_called()
            self.assertEqual(sandbox.run_profile('python-syntax',expected_snapshot={},_forge_regression=True)['status'],'INVALID_PROFILE')
        self.assertNotIn('forge-regression',sandbox.PROFILES)

    @unittest.skipUnless(os.environ.get('VC_TEST_FORGE_REPAIR_NATIVE')=='1','strict pinned native gate only')
    def test_approved_real_villacomputer_before_and_after(self):
        git=checkout._trusted_git()
        repo=Path(__file__).resolve().parents[1]
        with tempfile.TemporaryDirectory() as temp:
            root=Path(temp)
            mirrors=root/'mirrors'; mirrors.mkdir(mode=0o700)
            work=root/'work'; work.mkdir(mode=0o700)
            # Local object copy only, no credential use; CI checkout fetched
            # approved source history before this operator test.
            subprocess.run([git,'clone','--bare','--no-hardlinks','--no-local',str(repo),str(mirrors/'fixture.git')],
                           check=True,capture_output=True,timeout=45,
                           env={'PATH':'/usr/bin:/bin','HOME':'/nonexistent','GIT_CONFIG_NOSYSTEM':'1','GIT_CONFIG_GLOBAL':'/dev/null',
                                'GIT_TERMINAL_PROMPT':'0','GIT_ALLOW_PROTOCOL':'file'})
            registry=root/'registry.json'
            registry.write_text(json.dumps({'version':1,'repositories':{proof.REPOSITORY:{'mirror':'fixture.git','commit':proof.PIN}}}))
            registry.chmod(0o600)
            manifest=root/'manifest.json'
            new=Path(__file__).with_name('tool_forge.py').read_bytes()
            data={'repository':proof.REPOSITORY,'commit':proof.PIN,'path':proof.TARGET,'original_sha256':sandbox.FORGE_SOURCE_OLD,
                  'replacement_b64':base64.b64encode(new).decode()}
            manifest.write_text(json.dumps(data)); manifest.chmod(0o600)
            env={key:'1' for key in ('VC_SANDBOX_ENABLE','VC_REPOSITORY_PATCH_ENABLE','VC_FORGE_REGRESSION_ENABLE')}
            with patch.dict(os.environ,env):
                report=proof.verify(manifest,registry,mirrors,work)
                self.assertEqual(report['status'],'OK',report)
                self.assertTrue(report['before_truncated_without_kotlin_verified'])
                self.assertTrue(report['after_complete_with_kotlin_verified'])
                self.assertTrue(report['depth_dir_symlink_controls_verified'])
                self.assertTrue(report['after_syntax_verified'])
                self.assertNotEqual(report['before_sha256'],report['after_sha256'])
                self.assertFalse(report['release_ready'])
                self.assertEqual(list(work.iterdir()),[])
                data['replacement_b64']=base64.b64encode(new+b'\n# unauthorized').decode()
                manifest.write_text(json.dumps(data))
                self.assertEqual(proof.verify(manifest,registry,mirrors,work)['reason'],'PATCH_NOT_AUTHORIZED')
