"""Pinned Git -> filtered snapshot -> native syntax proof regression controls."""
import hashlib
import json
import os
from pathlib import Path
import shutil
import subprocess
import tempfile
import unittest
from unittest.mock import patch

try:
    from worker import repository_audit, repository_checkout, sandbox_runner
except ImportError:
    import repository_audit
    import repository_checkout
    import sandbox_runner


class SnapshotBindingTest(unittest.TestCase):
    def test_digest_matches_actual_filtered_bytes_and_detects_changes(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp, 'source')
            root.mkdir()
            entries = {'code.py':b'x = 42\n', 'sub/empty.txt':b'',
                       '.hidden.py':b'excluded', 'vendor/bad.py':b'excluded'}
            for name, data in entries.items():
                dest = root / name
                dest.parent.mkdir(parents=True, exist_ok=True)
                dest.write_bytes(data)
            manifest = {name:(len(data), hashlib.sha256(data).hexdigest()) for name, data in entries.items()}
            expected = sandbox_runner.expected_git_snapshot(manifest)
            self.assertEqual(expected['source_files'], 2)
            self.assertEqual(expected['syntax_files'], 1)
            self.assertEqual(expected['source_bytes'], len(entries['code.py']))
            self.assertEqual(expected, sandbox_runner.expected_git_snapshot(dict(reversed(list(manifest.items())))))
            for index in (0, 1):
                dest = Path(temp, str(index))
                dest.mkdir()
                fd = sandbox_runner._open_project(temp, 'source')
                budget = {'files':0,'entries':0,'bytes':0,'manifest':{}}
                try:
                    sandbox_runner._snapshot(fd, dest, budget)
                finally:
                    os.close(fd)
                actual = sandbox_runner._manifest_evidence(budget['manifest'])
                self.assertEqual(set(p.relative_to(dest).as_posix() for p in dest.rglob('*') if p.is_file()),
                                 {'code.py','sub/empty.txt'})
                if index == 0:
                    self.assertEqual(expected, actual)
                    (root/'code.py').write_bytes(b'x = 43\n')
                else:
                    self.assertNotEqual(expected, actual)

    def test_opt_in_required_before_private_source_access(self):
        with patch.dict(os.environ, {'VC_SANDBOX_ENABLE':'0'}), patch.object(repository_checkout, 'snapshot') as stage:
            report = repository_audit.audit('/private/registry','/private/mirrors','/private/work','owner/example')
            self.assertEqual(report['reason'],'BLOCKED_OPT_IN')
            stage.assert_not_called()
            self.assertNotIn('/private',json.dumps(report))


class PinnedRepositoryAuditTest(unittest.TestCase):
    def setUp(self):
        self.strict = os.environ.get('VC_TEST_NATIVE_SANDBOX') == '1'
        try:
            self.git_binary = repository_checkout._trusted_git()
        except repository_checkout.CheckoutError:
            if self.strict:
                self.fail('Native acceptance requires root-owned trusted Git; no fallback.')
            self.skipTest('Trusted operator Git unavailable; no fallback.')
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)
        self.source = self.root / 'source'
        self.source.mkdir()
        self.mirrors = self.root / 'mirrors'
        self.mirrors.mkdir(mode=0o700)
        self.work = self.root / 'work'
        self.work.mkdir(mode=0o700)
        self.registry = self.root / 'registry.json'
        self.git('init','-q')
        self.git('config','user.email','fixture@example.invalid')
        self.git('config','user.name','Local Fixture')
        self.git('config','commit.gpgsign','false')
        # Syntax-only: top-level runtime exception must NOT execute. Hidden and
        # vendor invalid syntax deliberately excluded by the existing filter.
        (self.source/'main.py').write_text('raise RuntimeError("must not execute")\n')
        (self.source/'readme.txt').write_text('content included in snapshot digest\n')
        (self.source/'.private.py').write_text('invalid syntax : =')
        (self.source/'vendor').mkdir()
        (self.source/'vendor/bad.py').write_text('invalid syntax : =')
        (self.source/'secrets.json').write_text('synthetic private canary')
        self.git('add','-f','.')
        self.git('commit','-qm','valid checked subset')
        self.pin = self.git('rev-parse','HEAD').strip()
        self.tree = self.git('rev-parse','HEAD^{tree}').strip()
        # Advance mutable HEAD; the original authorized commit still wins.
        (self.source/'main.py').write_text('bad syntax : =\n')
        self.git('add','main.py')
        self.git('commit','-qm','negative control')
        self.bad_pin = self.git('rev-parse','HEAD').strip()
        subprocess.run([self.git_binary,'clone','--bare','--no-hardlinks',str(self.source),str(self.mirrors/'fixture.git')],
                       check=True,capture_output=True,timeout=15)
        self.authorize(self.pin)

    def git(self, *args):
        return subprocess.check_output([self.git_binary,'-C',str(self.source),*args],text=True,stderr=subprocess.PIPE,timeout=15)

    def authorize(self,pin):
        self.registry.write_text(json.dumps({'version':1,'repositories':{'owner/fixture':{'mirror':'fixture.git','commit':pin}}}))
        self.registry.chmod(0o600)

    def run_audit(self, repo='owner/fixture'):
        with patch.dict(os.environ,{'VC_SANDBOX_ENABLE':'1'}):
            report = repository_audit.audit(self.registry,self.mirrors,self.work,repo)
        self.assertEqual(list(self.work.iterdir()), [], 'stage must be removed')
        raw = json.dumps(report)
        for private in (str(self.root),'private.py','secrets.json','vendor/bad.py','synthetic private canary','must not execute'):
            self.assertNotIn(private,raw)
        self.assertFalse(report['release_ready'])
        self.assertFalse(report['network_fetch_performed'])
        self.assertFalse(report['repository_code_executed'])
        return report

    def test_pinned_git_positive_and_real_syntax_negative(self):
        good = self.run_audit()
        self.assertEqual(good['commit'],self.pin)
        self.assertEqual(good['tree'],self.tree)
        self.assertEqual(good['staged_files'],5)
        self.assertEqual(good['expected_filtered_files'],2)
        self.assertEqual(good['excluded_files'],3)
        self.assertRegex(good['inventory_sha256'],r'^[0-9a-f]{64}$')
        self.assertRegex(good['expected_filtered_sha256'],r'^[0-9a-f]{64}$')
        if not self.strict and good['status'] == 'SANDBOX_UNAVAILABLE':
            self.assertFalse(good['syntax_passed'])
            self.assertFalse(good['sandbox_content_verified'])
            return  # Explicitly not native acceptance; strict CI may not take this path.
        self.assertEqual(good['status'],'OK',good)
        self.assertTrue(good['source_binding_verified'])
        self.assertTrue(good['sandbox_content_verified'])
        self.assertTrue(good['syntax_passed'])
        self.assertEqual(good['isolation_preflight'],'PASS')
        self.assertEqual(good['source_sha256'],good['expected_filtered_sha256'])
        self.assertEqual(good['syntax_files'],1)
        repeat = self.run_audit()
        for key in ('commit','tree','inventory_sha256','source_sha256','output_sha256'):
            self.assertEqual(repeat[key],good[key])
        self.assertTrue(repeat['syntax_passed'])
        self.authorize(self.bad_pin)
        bad = self.run_audit()
        self.assertEqual(bad['status'],'FAILED',bad)
        self.assertEqual(bad['isolation_preflight'],'PASS')
        self.assertTrue(bad['source_binding_verified'])
        self.assertFalse(bad['sandbox_content_verified'])
        self.assertFalse(bad['syntax_passed'])
        self.assertNotEqual(bad['expected_filtered_sha256'],good['expected_filtered_sha256'])

    def test_actual_stage_tamper_rejected_before_profile(self):
        original = repository_checkout.snapshot
        def tamper(*args, **kwargs):
            result = original(*args, **kwargs)
            (Path(result['workspace'])/'main.py').write_text('x = 99\n')
            return result
        # Change genuine staged bytes; do not mock runtime results. In strict
        # native CI the binding must reject before preflight/profile.
        with patch.object(repository_checkout,'snapshot',side_effect=tamper), patch.object(sandbox_runner,'_collect',wraps=sandbox_runner._collect) as collect:
            result = self.run_audit()
            collect.assert_not_called()
        if not self.strict and result['status'] == 'SANDBOX_UNAVAILABLE':
            self.assertFalse(result['syntax_passed'])
            return
        self.assertEqual(result['status'],'SOURCE_MISMATCH',result)
        self.assertFalse(result['source_binding_verified'])
        self.assertFalse(result['syntax_passed'])

    def test_unauthorized_repository_never_stages(self):
        report = self.run_audit('owner/other')
        self.assertEqual(report['reason'],'REPOSITORY_NOT_AUTHORIZED')
        self.assertEqual(report['status'],'BLOCKED')


if __name__ == '__main__':
    unittest.main()
