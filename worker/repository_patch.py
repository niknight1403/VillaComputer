"""Operator-only temporary, pinned one-file Python syntax repair proof.

No network, source execution, Git write, model invocation or persistent output.
"""
import argparse
import base64
import hashlib
import json
import os
from pathlib import Path
import re
import secrets
import shutil
import stat

try:
    from . import repository_checkout as checkout, sandbox_runner as sandbox
except ImportError:
    import repository_checkout as checkout
    import sandbox_runner as sandbox

MAX_REPLACEMENT = 65536
MAX_MANIFEST = 100000
SHA = re.compile(r'[0-9a-f]{64}\Z')


def _read_manifest(path):
    def unique(pairs):
        result={}
        for key,value in pairs:
            if key in result: raise ValueError('duplicate')
            result[key]=value
        return result
    fd=os.open(path,os.O_RDONLY|os.O_NOFOLLOW|os.O_NONBLOCK)
    with os.fdopen(fd,'rb') as stream:
        info=os.fstat(stream.fileno())
        if not stat.S_ISREG(info.st_mode) or info.st_uid!=os.geteuid() or info.st_mode&0o077:
            raise ValueError('private manifest required')
        raw=stream.read(MAX_MANIFEST+1)
    if len(raw)>MAX_MANIFEST: raise ValueError('limit')
    data=json.loads(raw,object_pairs_hook=unique)
    if not isinstance(data,dict) or set(data)!={'repository','commit','path','original_sha256','replacement_b64'}:
        raise ValueError('fields')
    if not all(isinstance(v,str) for v in data.values()): raise ValueError('types')
    if not checkout.REPO.fullmatch(data['repository']) or not checkout.OID.fullmatch(data['commit']) or not SHA.fullmatch(data['original_sha256']):
        raise ValueError('pin')
    parts=checkout._parts(data['path'])
    if any(sandbox._skip(part) for part in parts) or not parts[-1].endswith('.py'):
        raise ValueError('path')
    replacement=base64.b64decode(data['replacement_b64'],validate=True)
    if not 0<len(replacement)<=MAX_REPLACEMENT or hashlib.sha256(replacement).hexdigest()==data['original_sha256']:
        raise ValueError('replacement')
    return data,parts,replacement


def _replace(stage,parts,original,replacement):
    parent=sandbox._open_project(stage,'/'.join(parts[:-1]) or '.')
    name=parts[-1]
    temp='.vc-patch-'+secrets.token_hex(16)
    try:
        fd=os.open(name,os.O_RDONLY|os.O_NOFOLLOW|os.O_NONBLOCK,dir_fd=parent)
        with os.fdopen(fd,'rb') as stream:
            info=os.fstat(stream.fileno())
            if not stat.S_ISREG(info.st_mode) or info.st_nlink!=1 or info.st_size>MAX_REPLACEMENT:
                raise ValueError('source')
            if hashlib.sha256(stream.read(MAX_REPLACEMENT+1)).hexdigest()!=original:
                raise ValueError('source mismatch')
        fd=os.open(temp,os.O_WRONLY|os.O_EXCL|os.O_CREAT|os.O_NOFOLLOW,0o600,dir_fd=parent)
        with os.fdopen(fd,'wb') as stream:
            stream.write(replacement)
        os.replace(temp,name,src_dir_fd=parent,dst_dir_fd=parent)
    finally:
        try: os.unlink(temp,dir_fd=parent)
        except FileNotFoundError: pass
        os.close(parent)


def _proof(stage,expected):
    return sandbox.run_profile('python-syntax',stage.name,stage.parent,expected_snapshot=expected)


def _verified(proof,expected):
    return (proof.get('source_binding_verified') is True
            and proof.get('isolation_preflight')=='PASS' and proof.get('sandbox')=='bubblewrap'
            and all(proof.get(k)==v for k,v in expected.items()))


def repair(manifest,registry,mirror_root,workspace_root):
    def blocked(reason,**extra):
        return {'status':'BLOCKED','reason':reason,'release_ready':False,
                'network_fetch_performed':False,'repository_code_executed':False,**extra}
    if os.environ.get('VC_REPOSITORY_PATCH_ENABLE')!='1' or os.environ.get('VC_SANDBOX_ENABLE')!='1':
        return blocked('BLOCKED_OPT_IN')
    try:
        data,parts,replacement=_read_manifest(manifest)
    except Exception:
        return blocked('INVALID_PATCH_MANIFEST')
    try:
        staged=checkout.snapshot(registry,mirror_root,workspace_root,data['repository'],_include_manifest=True)
    except Exception:
        return blocked('STAGING_FAILED')
    stage=Path(staged['workspace'])
    def verify_stage():
        inventory=staged['_manifest']
        entry=inventory.get(data['path'])
        if staged['commit']!=data['commit'] or not entry or entry[0]>MAX_REPLACEMENT or entry[1]!=data['original_sha256']:
            return blocked('PIN_OR_SOURCE_MISMATCH')
        before=sandbox.expected_git_snapshot(inventory)
        evidence=_proof(stage,before)
        if not (_verified(evidence,before) and evidence.get('status')=='FAILED' and evidence.get('sandbox_syntax_failure_verified') is True):
            return blocked('BEFORE_SYNTAX_DEFECT_NOT_VERIFIED')
        _replace(stage,parts,data['original_sha256'],replacement)
        changed=dict(inventory)
        changed[data['path']]=(len(replacement),hashlib.sha256(replacement).hexdigest())
        after=sandbox.expected_git_snapshot(changed)
        evidence2=_proof(stage,after)
        report=blocked('AFTER_SYNTAX_NOT_VERIFIED',before_sha256=before['source_sha256'],before_defect_verified=True,
                       expected_after_sha256=after['source_sha256'])
        if (_verified(evidence2,after) and evidence2.get('status')=='OK' and evidence2.get('sandbox_content_verified') is True
            and evidence2.get('exit_code')==0 and before['source_sha256']!=after['source_sha256']):
            report={'status':'OK','repository':staged['repository'],'commit':staged['commit'],'tree':staged['tree'],
                    'inventory_sha256':staged['inventory_sha256'],'before_sha256':before['source_sha256'],
                    'after_sha256':after['source_sha256'],'original_sha256':data['original_sha256'],
                    'replacement_sha256':changed[data['path']][1],'before_defect_verified':True,
                    'after_syntax_verified':True,'network_fetch_performed':False,
                    'repository_code_executed':False,'release_ready':False}
        return report
    try:
        try: report=verify_stage()
        except Exception: report=blocked('REPAIR_FAILED')
    finally:
        cleanup_failed=False
        try: shutil.rmtree(stage)
        except OSError: cleanup_failed=True
    return blocked('STAGE_CLEANUP_FAILED') if cleanup_failed else report


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    for key in ('manifest','registry','mirror-root','workspace-root'): parser.add_argument('--'+key,required=True)
    args=parser.parse_args()
    result=repair(args.manifest,args.registry,args.mirror_root,args.workspace_root)
    print(json.dumps(result,sort_keys=True))
    return 0 if result['status']=='OK' else 2


if __name__=='__main__': raise SystemExit(main())
