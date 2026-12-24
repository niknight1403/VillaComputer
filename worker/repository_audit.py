"""Operator-only local pinned Git syntax audit.

This command is not a network checkout, dispatched API job, general command
runner or release check. It uses the existing opt-in isolated syntax profile.
Only measured evidence is returned; the private stage always gets removed.
"""
from __future__ import annotations

import argparse
import json
import os
from pathlib import Path
import shutil

try:
    from . import repository_checkout, sandbox_runner
except ImportError:
    import repository_checkout
    import sandbox_runner

FILTER_POLICY = 'vc-sandbox-filter-v1'


def audit(registry, mirror_root, workspace_root, repository):
    """Stage verified pinned Git objects and bind the actual filtered snapshot."""
    def blocked(reason):
        return {'status':'BLOCKED', 'reason':reason, 'release_ready':False,
                'network_fetch_performed':False, 'repository_code_executed':False}
    # Staging itself reads private source, so check explicit opt-in before doing it.
    if os.environ.get('VC_SANDBOX_ENABLE') != '1':
        return blocked('BLOCKED_OPT_IN')
    try:
        staged = repository_checkout.snapshot(registry, mirror_root, workspace_root, repository,
                                              _include_manifest=True)
    except repository_checkout.CheckoutError as exc:
        # CheckoutError uses fixed codes only, not host paths or command output.
        return blocked(str(exc))
    except Exception:
        # Fail closed even on unexpected internal errors; never emit traceback paths.
        return blocked('STAGING_FAILED')

    stage = Path(staged['workspace'])
    try:
        expected = sandbox_runner.expected_git_snapshot(staged['_manifest'])
        proof = sandbox_runner.run_profile('python-syntax', stage.name, stage.parent,
                                           expected_snapshot=expected)
        verified = (proof.get('source_binding_verified') is True
                    and all(proof.get(key) == value for key, value in expected.items()))
        success = (verified and expected['syntax_files'] > 0
                   and proof.get('sandbox_content_verified') is True
                   and proof.get('status') == 'OK'
                   and proof.get('profile') == 'python-syntax'
                   and proof.get('sandbox') == 'bubblewrap'
                   and proof.get('isolation_preflight') == 'PASS'
                   and proof.get('exit_code') == 0)
        # Expose only fixed status and measured evidence, never nested runner
        # detail, raw errors, registry entries, filenames, or staging paths.
        status = 'OK' if success else proof.get('status')
        if not success and status == 'OK':
            status = 'SOURCE_MISMATCH'
        report = {
            'status':status, 'repository':staged['repository'], 'commit':staged['commit'],
            'tree':staged['tree'], 'inventory_sha256':staged['inventory_sha256'],
            'staged_files':staged['files'], 'staged_bytes':staged['bytes'],
            'filter_policy':FILTER_POLICY, 'expected_filtered_files':expected['source_files'],
            'excluded_files':staged['files'] - expected['source_files'],
            'expected_filtered_sha256':expected['source_sha256'],
            'source_binding_verified':verified,
            'sandbox_content_verified':success, 'profile':'python-syntax',
            'syntax_passed':success, 'network_fetch_performed':False,
            'repository_code_executed':False, 'release_ready':False,
        }
        if verified:
            report.update(expected)
        for key in ('sandbox', 'isolation_preflight', 'exit_code', 'output_bytes', 'output_sha256'):
            if key in proof:
                report[key] = proof[key]
    except Exception:
        report = blocked('AUDIT_FAILED')
    finally:
        cleanup_failed = False
        try:
            shutil.rmtree(stage)
        except OSError:
            cleanup_failed = True
    # Do not claim completion if the private stage could not be removed.
    return blocked('STAGE_CLEANUP_FAILED') if cleanup_failed else report


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--registry', required=True)
    parser.add_argument('--mirror-root', required=True)
    parser.add_argument('--workspace-root', required=True)
    parser.add_argument('repository')
    args = parser.parse_args()
    report = audit(args.registry, args.mirror_root, args.workspace_root, args.repository)
    print(json.dumps(report, sort_keys=True))
    return 0 if report.get('status') == 'OK' else 2


if __name__ == '__main__':
    raise SystemExit(main())
