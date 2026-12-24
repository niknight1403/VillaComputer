"""Mandatory native sandbox gate; no fixture/mock substitution or host fallback."""
import json
import os
from pathlib import Path
import tempfile
from worker.sandbox_runner import run_profile


def main():
    os.environ['VC_SANDBOX_ENABLE'] = '1'
    with tempfile.TemporaryDirectory(prefix='vc-acceptance-') as base:
        project = Path(base, 'fixture')
        tests = project / 'tests'
        tests.mkdir(parents=True, mode=0o700)
        target = tests / 'test_actual.py'
        target.write_text('import unittest,os,socket\nclass TestIsolation(unittest.TestCase):\n'
                          '    def test_math(self): self.assertEqual(2+2,4)\n'
                          '    def test_socket_blocked(self):\n        with self.assertRaises(PermissionError): socket.socket()\n'
                          '    def test_no_home(self): self.assertFalse(os.path.exists("/home"))\n')
        success = run_profile('python-unittest', 'fixture', base)
        print(json.dumps({'acceptance':'native-test','report':success}, sort_keys=True), flush=True)
        if success.get('status') != 'OK' or success.get('isolation_preflight') != 'PASS' or success.get('exit_code') != 0:
            raise SystemExit('Native sandbox acceptance is blocked or failed; no host fallback.')
        target.write_text('import unittest\nclass TestRealFailure(unittest.TestCase):\n    def test_fail(self): self.assertEqual(1,2)\n')
        failed = run_profile('python-unittest', 'fixture', base)
        print(json.dumps({'acceptance':'native-negative','report':failed}, sort_keys=True), flush=True)
        if failed.get('status') != 'FAILED' or failed.get('isolation_preflight') != 'PASS' or failed.get('exit_code') == 0:
            raise SystemExit('Native sandbox negative control was not verified.')
        syntax = run_profile('python-syntax', 'fixture', base)
        print(json.dumps({'acceptance':'native-syntax','report':syntax}, sort_keys=True), flush=True)
        if syntax.get('status') != 'OK' or syntax.get('isolation_preflight') != 'PASS':
            raise SystemExit('Native syntax gate was not verified.')
        if (project / '.vc-write-probe').exists():
            raise SystemExit('Project snapshot was modified unexpectedly.')
        print('Native sandbox positive and negative controls passed.')

if __name__ == '__main__':
    main()
