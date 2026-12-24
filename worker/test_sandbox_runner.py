import hashlib
import os
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import sandbox_runner as runner


class SandboxRunnerTest(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.base = Path(self.temp.name)
        self.repo = self.base / 'repo'
        self.repo.mkdir()
        (self.repo / 'tests').mkdir()
        (self.repo / 'tests/test_demo.py').write_text(
            'import unittest\nclass TestDemo(unittest.TestCase):\n'
            '    def test_real(self): self.assertEqual(2 + 2, 4)\n')

    def test_opt_in_and_profile_gate_before_execution(self):
        with patch.dict(os.environ, {'VC_SANDBOX_ENABLE': '0'}), patch.object(runner, '_collect') as invoke:
            self.assertEqual(runner.run_profile('python-unittest', 'repo', self.base)['status'], 'BLOCKED_OPT_IN')
            self.assertEqual(runner.run_profile('sh -c whoami', 'repo', self.base)['status'], 'INVALID_PROFILE')
            invoke.assert_not_called()

    def test_reject_absolute_and_parent_paths(self):
        with patch.dict(os.environ, {'VC_SANDBOX_ENABLE': '1'}), patch.object(runner, '_collect') as invoke:
            for path in ('../etc', '/etc', 'repo/../repo', 'repo\x00'):
                self.assertEqual(runner.run_profile('python-unittest', path, self.base)['status'], 'OUTSIDE_WORKSPACE')
            invoke.assert_not_called()

    def test_path_component_symlink_refused(self):
        (self.base / 'alias').symlink_to(self.repo, target_is_directory=True)
        with self.assertRaises(OSError):
            runner._open_project(self.base, 'alias')

    def test_snapshot_ignores_secret_files_symlinks_and_hidden_dirs(self):
        (self.repo / '.env').write_text('private-canary')
        (self.repo / 'signing.p12').write_text('private-canary')
        (self.repo / 'link.txt').symlink_to('/etc/passwd')
        (self.repo / '.git').mkdir()
        (self.repo / '.git/config').write_text('private-canary')
        with tempfile.TemporaryDirectory() as output:
            fd = runner._open_project(self.base, 'repo')
            budget = {'files': 0, 'entries': 0, 'bytes': 0}
            try:
                runner._snapshot(fd, output, budget)
            finally:
                os.close(fd)
            self.assertEqual([p.relative_to(output).as_posix() for p in Path(output).rglob('*')],
                             ['tests', 'tests/test_demo.py'])
            self.assertEqual(budget['files'], 1)

    def test_snapshot_rejects_hardlinked_file(self):
        os.link(self.repo / 'tests/test_demo.py', self.repo / 'link.py')
        with tempfile.TemporaryDirectory() as output:
            fd = runner._open_project(self.base, 'repo')
            try:
                with self.assertRaises(runner.InvalidProject):
                    runner._snapshot(fd, output, {'files': 0, 'entries': 0, 'bytes': 0})
            finally:
                os.close(fd)

    def test_snapshot_limit_fails_not_truncates(self):
        with tempfile.TemporaryDirectory() as output, patch.object(runner, 'MAX_FILE_BYTES', 10):
            fd = runner._open_project(self.base, 'repo')
            try:
                with self.assertRaises(runner.InputLimit):
                    runner._snapshot(fd, output, {'files': 0, 'entries': 0, 'bytes': 0})
            finally:
                os.close(fd)

    def test_sandbox_unavailable_refuses_host_fallback(self):
        with patch.dict(os.environ, {'VC_SANDBOX_ENABLE': '1'}), patch.object(runner, '_trusted_system_file', return_value=None), patch.object(runner, '_collect') as invoke:
            self.assertEqual(runner.run_profile('python-unittest', 'repo', self.base)['status'], 'SANDBOX_UNAVAILABLE')
            invoke.assert_not_called()

    def test_failed_preflight_never_executes_profile(self):
        with patch.dict(os.environ, {'VC_SANDBOX_ENABLE': '1'}), patch.object(runner, '_trusted_system_file', side_effect=lambda x: x), patch.object(runner, '_trusted_runtime_dirs', return_value=True), patch.object(runner.platform, 'system', return_value='Linux'), patch.object(runner.os, 'geteuid', return_value=1000), patch.object(runner, '_seccomp_program', return_value=b'fixture'), patch.object(runner, '_collect', return_value=({'status': 'FAILED'}, b'fixture')) as invoke:
            result = runner.run_profile('python-unittest', 'repo', self.base)
            self.assertEqual(result['status'], 'SANDBOX_UNAVAILABLE')
            self.assertEqual(invoke.call_count, 1)
            self.assertIn(runner.PREFLIGHT, invoke.call_args.args[0])
            self.assertNotIn(runner.PROFILES['python-unittest'], invoke.call_args.args[0])

    def test_command_is_fixed_and_no_network_or_credentials_mounted(self):
        command = runner._command('/tmp/fixture', '/usr/bin/python3', '/usr/bin/bwrap', '/usr/bin/prlimit', 3, runner.PROFILES['python-syntax'])
        self.assertIn('--unshare-all', command)
        self.assertNotIn('--share-net', command)
        self.assertIn('--disable-userns', command)
        self.assertIn('--clearenv', command)
        self.assertIn('--ro-bind', command)
        self.assertIn('--seccomp', command)
        self.assertNotIn('/home', command)
        self.assertNotIn('/etc', command)
        self.assertEqual(command[-1], runner.PROFILES['python-syntax'])

    # These harmless local fixtures test the pipe/deadline helper; they do not
    # constitute a project sandbox or execution acceptance.
    def test_count_hash_without_raw_output(self):
        with tempfile.TemporaryFile() as f:
            report, raw = runner._collect([sys.executable, '-I', '-c', 'print("fixture")'], f.fileno(), 3)
        self.assertEqual(report['status'], 'OK')
        self.assertEqual(raw, b'')
        self.assertEqual(report['output_sha256'], hashlib.sha256(b'fixture\n').hexdigest())

    def test_output_budget_terminates_generator(self):
        with tempfile.TemporaryFile() as f, patch.object(runner, 'MAX_OUTPUT_BYTES', 200):
            report, raw = runner._collect([sys.executable, '-I', '-c', 'while True: print("x" * 1000)'], f.fileno(), 3)
        self.assertEqual(report['status'], 'OUTPUT_LIMIT')
        self.assertEqual(report['output_bytes'], 200)
        self.assertEqual(raw, b'')

    def test_timeout_terminates_fixture(self):
        with tempfile.TemporaryFile() as f:
            report, _ = runner._collect([sys.executable, '-I', '-c', 'import time; time.sleep(10)'], f.fileno(), 0.1)
        self.assertEqual(report['status'], 'TIMEOUT')
        self.assertNotEqual(report['exit_code'], 0)

    def test_preflight_classification_omits_raw_text(self):
        self.assertEqual(runner._preflight_reason({'status':'FAILED'},b'bwrap: operation not permitted'), 'ISOLATION_PERMISSION_DENIED')
        self.assertEqual(runner._preflight_reason({'status':'FAILED'},b'bwrap: unknown option --example'), 'BWRAP_OPTION_UNSUPPORTED')
        self.assertEqual(runner._preflight_reason({'status':'FAILED'},b'fixture private path'), 'ISOLATION_PREFLIGHT_FAILED')
        self.assertEqual(runner._preflight_reason({'status':'FAILED','exit_code':83},b'fixture private path'), 'UNEXPECTED_ENVIRONMENT')
        self.assertEqual(runner._preflight_reason({'status':'FAILED','exit_code':93},b''), 'PROJECT_WRITABLE')
        self.assertIn("os.environ.get('PWD', '/project') != '/project'", runner.PREFLIGHT)
        self.assertIn("os.getcwd() != '/project'", runner.PREFLIGHT)

    def test_native_sandbox_or_explicitly_unavailable(self):
        with patch.dict(os.environ, {'VC_SANDBOX_ENABLE': '1'}):
            result = runner.run_profile('python-unittest', 'repo', self.base)
            self.assertIn(result['status'], ('OK', 'SANDBOX_UNAVAILABLE'), str(result))
            if result['status'] == 'OK':
                self.assertEqual(result['isolation_preflight'], 'PASS')
                self.assertEqual(result['exit_code'], 0)
                self.assertGreater(result['output_bytes'], 0)
                # A fixture with no tests must not be reported as a successful test run.
                (self.repo / 'tests/test_demo.py').unlink()
                empty = runner.run_profile('python-unittest', 'repo', self.base)
                self.assertEqual(empty['status'], 'FAILED', str(empty))
                self.assertNotEqual(empty['exit_code'], 0)
            else:
                self.assertNotIn('isolation_preflight', result)
        print('Native sandbox acceptance:', result['status'])


if __name__ == '__main__':
    unittest.main()
