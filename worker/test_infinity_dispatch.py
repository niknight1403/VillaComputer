import json
import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

try:
    from .worker import Worker
except ImportError:
    from worker import Worker

class InfinityDispatchTest(unittest.TestCase):
    def make_worker(self):
        return Worker('http://127.0.0.1:33333', 'fixture-1', 'a'*32)

    def test_real_forge_audit_through_worker(self):
        with tempfile.TemporaryDirectory() as d, patch.dict(os.environ, {'VC_WORKSPACE':d}, clear=True):
            Path(d,'package.json').write_text('{}')
            worker=self.make_worker()
            job={'id':'forge-fixture','kind':'tool_forge_audit','attempts':1,'max_attempts':1,'payload':{'project':'.'}}
            report=worker.run(job)
            self.assertEqual(report['status'],'OK')
            self.assertIn('node',report['project_stacks'])
            self.assertFalse(report['install_performed'])
            self.assertGreater(len(report['tools']),20)
            self.assertLess(len(json.dumps(report)),60000)
            with self.assertRaisesRegex(ValueError,'SINGLE_ATTEMPT'):
                worker.run({**job,'attempts':2})
            with self.assertRaisesRegex(ValueError,'OUTSIDE_WORKSPACE'):
                worker.run({**job,'payload':{'project':'../'}})
            with self.assertRaisesRegex(ValueError,'INVALID_TOOL_FORGE_PAYLOAD'):
                worker.run({**job,'payload':{'project':'.','cmd':'not allowed'}})

    def test_unconfigured_jobs_refused(self):
        with tempfile.TemporaryDirectory() as d, patch.dict(os.environ,{'VC_WORKSPACE':d},clear=True):
            worker=self.make_worker()
            with self.assertRaisesRegex(ValueError,'MESH_NOT_CONFIGURED'):
                worker.run({'kind':'mesh_inference','max_attempts':1,'attempts':1,'payload':{}})
            with self.assertRaisesRegex(ValueError,'BLOCKED_OPT_IN'):
                worker.run({'kind':'sandbox_run','max_attempts':1,'attempts':1,'payload':{'profile':'python-syntax'}})
            # None of these kinds can be leased when the worker is not configured.
            self.assertIsNone(worker.claim(['mesh_inference','sandbox_run']))
        with patch.dict(os.environ,{},clear=True):
            worker=self.make_worker()
            self.assertIsNone(worker.claim(['tool_forge_audit']))

    def test_local_mesh_refuses_credential_text_before_network(self):
        try:
            from .mesh_router import _task, MeshError
        except ImportError:
            from mesh_router import _task, MeshError
        with patch.dict(os.environ, {'VC_WORKER_KEY':'example-fixture-key-123456789'},clear=True):
            with self.assertRaisesRegex(MeshError,'CREDENTIAL_TEXT_BLOCKED'):
                _task({'capability':'chat','prompt':'example-fixture-key-123456789'})
            with self.assertRaisesRegex(MeshError,'CREDENTIAL_TEXT_BLOCKED'):
                _task({'capability':'chat','prompt':'Bearer ' + 'x'*16})
