"""One operator-pinned semantic repair proof, never a generic test runner."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import shutil
try:
    from . import repository_checkout as checkout, repository_patch as patch, sandbox_runner as sandbox
except ImportError:
    import repository_checkout as checkout
    import repository_patch as patch
    import sandbox_runner as sandbox

REPOSITORY='niknight1403/VillaComputer'
PIN='a49a4890a83d5f6bbc7cc35ec6a5280dce846a76'
TREE='d55e10f99417d3fc68364649574f06dfd15ff1f3'
TARGET='worker/tool_forge.py'


def verify(manifest,registry,mirror_root,workspace_root):
    def blocked(reason):
        return {'status':'BLOCKED','reason':reason,'release_ready':False,'network_fetch_performed':False}
    if any(os.environ.get(key)!='1' for key in ('VC_SANDBOX_ENABLE','VC_REPOSITORY_PATCH_ENABLE','VC_FORGE_REGRESSION_ENABLE')):
        return blocked('BLOCKED_OPT_IN')
    try:
        data,parts,replacement=patch._read_manifest(manifest)
        if (data['repository'],data['commit'],data['path'],data['original_sha256'],hashlib.sha256(replacement).hexdigest()) != (
                REPOSITORY,PIN,TARGET,sandbox.FORGE_SOURCE_OLD,sandbox.FORGE_SOURCE_NEW):
            return blocked('PATCH_NOT_AUTHORIZED')
        staged=checkout.snapshot(registry,mirror_root,workspace_root,REPOSITORY,_include_manifest=True)
    except Exception:
        return blocked('STAGING_OR_MANIFEST_FAILED')
    stage=Path(staged['workspace'])
    def run():
        inventory=staged['_manifest']
        entry=inventory.get(TARGET)
        if staged['commit']!=PIN or staged['tree']!=TREE or not entry or entry[1]!=sandbox.FORGE_SOURCE_OLD:
            return blocked('PIN_OR_SOURCE_MISMATCH')
        original=(stage/TARGET).read_bytes()
        if original.count(b'MAX_DEPTH = 8\n')!=1 or original.replace(b'MAX_DEPTH = 8\n',b'MAX_DEPTH = 12\n')!=replacement:
            return blocked('PATCH_NOT_AUTHORIZED')
        before=sandbox.expected_git_snapshot(inventory)
        result=sandbox.run_profile('python-syntax',stage.name,stage.parent,expected_snapshot=before,_forge_regression=True)
        if not (patch._verified(result,before) and result.get('status')=='FAILED' and result.get('forge_defect_verified') is True):
            return blocked('BEFORE_DEFECT_NOT_VERIFIED')
        patch._replace(stage,parts,sandbox.FORGE_SOURCE_OLD,replacement)
        changed=dict(inventory)
        changed[TARGET]=(len(replacement),sandbox.FORGE_SOURCE_NEW)
        after=sandbox.expected_git_snapshot(changed)
        result=sandbox.run_profile('python-syntax',stage.name,stage.parent,expected_snapshot=after,_forge_regression=True)
        if not (patch._verified(result,after) and result.get('status')=='OK' and result.get('forge_regression_verified') is True):
            return blocked('AFTER_REGRESSION_NOT_VERIFIED')
        syntax=patch._proof(stage,after)
        if not (patch._verified(syntax,after) and syntax.get('status')=='OK' and syntax.get('sandbox_content_verified') is True):
            return blocked('AFTER_SYNTAX_NOT_VERIFIED')
        return {'status':'OK','repository':REPOSITORY,'commit':PIN,'tree':TREE,
                'inventory_sha256':staged['inventory_sha256'],'before_sha256':before['source_sha256'],'after_sha256':after['source_sha256'],
                'before_truncated_without_kotlin_verified':True,'after_complete_with_kotlin_verified':True,
                'depth_dir_symlink_controls_verified':True,'after_syntax_verified':True,
                'audited_scanner_function_executed_in_sandbox':True,'arbitrary_source_execution':False,
                'network_fetch_performed':False,'release_ready':False}
    try:
        try: report=run()
        except Exception: report=blocked('REGRESSION_FAILED')
    finally:
        cleanup=False
        try: shutil.rmtree(stage)
        except OSError: cleanup=True
    return blocked('STAGE_CLEANUP_FAILED') if cleanup else report


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    for key in ('manifest','registry','mirror-root','workspace-root'): parser.add_argument('--'+key,required=True)
    args=parser.parse_args()
    report=verify(args.manifest,args.registry,args.mirror_root,args.workspace_root)
    print(json.dumps(report,sort_keys=True))
    return 0 if report['status']=='OK' else 2


if __name__=='__main__': raise SystemExit(main())
