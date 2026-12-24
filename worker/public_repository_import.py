"""Opt-in operator-only anonymous HTTPS acquisition of a fixed approved Git pin.

No GitHub credentials, mutable refs, remote writes, checkout hooks, user URLs,
dependency install, or source execution. Temporary objects and source removed.
"""
from __future__ import annotations

import argparse
import json
import os
from pathlib import Path
import resource
import re
import shutil
import signal
import stat
import subprocess
import tempfile
import time

try:
    from . import repository_checkout as checkout
except ImportError:
    import repository_checkout as checkout

# The sole owner-approved test repository and exact immutable test revision.
APPROVED = {'niknight1403/VillaComputer': 'eca928bd95521828ec1f46a1381d8b8c0869ffb4'}
MAX_FILE = 16 * 1024 * 1024
MAX_DISK = 32 * 1024 * 1024
MAX_ENTRIES = 256
TIMEOUT = 45


def _trusted_helper():
    path = Path('/usr/lib/git-core')
    helper = (path/'git-remote-https').resolve(strict=True)
    for item in (path, helper, *helper.parents):
        info = item.stat()
        if info.st_uid != 0 or info.st_mode & 0o022:
            raise checkout.CheckoutError('TRUSTED_GIT_HELPER_UNAVAILABLE')
    if not helper.is_file() or not os.access(helper, os.X_OK):
        raise checkout.CheckoutError('TRUSTED_GIT_HELPER_UNAVAILABLE')
    return str(path)


def _environment(helper):
    return {'PATH':'/usr/bin:/bin','HOME':'/nonexistent','LANG':'C','LC_ALL':'C',
            'GIT_EXEC_PATH':helper,'GIT_CONFIG_NOSYSTEM':'1','GIT_CONFIG_GLOBAL':'/dev/null',
            'GIT_TERMINAL_PROMPT':'0','GIT_NO_REPLACE_OBJECTS':'1','GIT_NO_LAZY_FETCH':'1',
            'GIT_ALLOW_PROTOCOL':'https','GIT_PROTOCOL_FROM_USER':'0'}


def _command(git, *args):
    return [git, '-c','protocol.allow=never','-c','protocol.https.allow=always',
            '-c','http.followRedirects=false','-c','http.sslVerify=true',
            '-c','http.proxy=','-c','http.extraHeader=','-c','credential.helper=',
            '-c','core.hooksPath=/dev/null','-c','core.fsmonitor=false',
            '-c','fetch.unpackLimit=1','-c','fetch.fsckObjects=true',
            '-c','transfer.fsckObjects=true','-c','gc.auto=0',*args]


def _fetch_command(git, mirror, repository, pin):
    if APPROVED.get(repository) != pin or not checkout.OID.fullmatch(pin):
        raise checkout.CheckoutError('PIN_NOT_AUTHORIZED')
    return _command(git,'--git-dir',str(mirror),'fetch','--depth=1','--no-tags',
                    '--no-recurse-submodules','--no-write-fetch-head','--no-auto-maintenance',
                    'https://github.com/'+repository+'.git',pin)


def _measure(root, *, transient=False):
    count = total = 0
    for parent, directories, files in os.walk(root, followlinks=False):
        for name in directories + files:
            try:
                info = (Path(parent)/name).lstat()
            except FileNotFoundError:
                if transient:
                    continue  # Git atomically renames temporary pack/lock files.
                raise
            count += 1
            if count > MAX_ENTRIES:
                raise checkout.CheckoutError('DISK_LIMIT')
            if stat.S_ISREG(info.st_mode):
                if info.st_nlink != 1 or info.st_size > MAX_FILE:
                    raise checkout.CheckoutError('DISK_LIMIT')
                total += info.st_size
            elif not stat.S_ISDIR(info.st_mode):
                raise checkout.CheckoutError('UNSAFE_DOWNLOAD_LAYOUT')
            if total > MAX_DISK:
                raise checkout.CheckoutError('DISK_LIMIT')
    return total


def _run(command, helper, scratch, deadline):
    def limit():
        resource.setrlimit(resource.RLIMIT_FSIZE,(MAX_FILE,MAX_FILE))
        resource.setrlimit(resource.RLIMIT_AS,(512*1024*1024,512*1024*1024))
        resource.setrlimit(resource.RLIMIT_CPU,(30,30))
        resource.setrlimit(resource.RLIMIT_NOFILE,(64,64))
        resource.setrlimit(resource.RLIMIT_CORE,(0,0))
    proc = subprocess.Popen(command, cwd='/',env=_environment(helper),
                            stdin=subprocess.DEVNULL,stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL,
                            start_new_session=True,preexec_fn=limit)
    try:
        while proc.poll() is None:
            _measure(scratch, transient=True)
            if time.monotonic() >= deadline:
                raise checkout.CheckoutError('TIME_LIMIT')
            time.sleep(0.05)
        if proc.returncode:
            raise checkout.CheckoutError('ACQUISITION_FAILED')
        _measure(scratch)
    finally:
        if proc.poll() is None:
            try: os.killpg(proc.pid,signal.SIGKILL)
            except ProcessLookupError: pass
        proc.wait(timeout=5)


def _validate_objects(objects):
    # No promisor/alternate stores or executable repository metadata. Fetch is
    # forced to retain a pack and the temporary store is operator-private.
    if not objects.is_dir() or objects.is_symlink():
        raise checkout.CheckoutError('UNSAFE_DOWNLOAD_LAYOUT')
    for item in objects.iterdir():
        if item.name not in ('info','pack') and not re.fullmatch('[0-9a-f]{2}',item.name):
            raise checkout.CheckoutError('UNSAFE_DOWNLOAD_LAYOUT')
        if not item.is_dir() or item.is_symlink():
            raise checkout.CheckoutError('UNSAFE_DOWNLOAD_LAYOUT')
        for child in item.iterdir():
            if item.name=='pack':
                allowed = re.fullmatch(r'pack-[0-9a-f]{40}\.(?:pack|idx|rev)',child.name)
            elif item.name=='info':
                allowed = False
            else:
                allowed = re.fullmatch('[0-9a-f]{38}',child.name)
            if not allowed or not child.is_file() or child.is_symlink():
                raise checkout.CheckoutError('UNSAFE_DOWNLOAD_LAYOUT')


def import_pinned(repository, pin):
    def blocked(reason):
        return {'status':'BLOCKED','reason':reason,'release_ready':False,
                'source_executed':False,'remote_mutation':False}
    if os.environ.get('VC_PUBLIC_IMPORT_ENABLE') != '1':
        return blocked('BLOCKED_OPT_IN')
    if not isinstance(repository,str) or not isinstance(pin,str) or APPROVED.get(repository)!=pin:
        return blocked('PIN_NOT_AUTHORIZED')
    try:
        git = checkout._trusted_git()
        helper = _trusted_helper()
        with tempfile.TemporaryDirectory(prefix='vc-public-import-',dir='/tmp') as tmp:
            root=Path(tmp)
            mirrors=root/'mirrors'; mirrors.mkdir(mode=0o700)
            work=root/'work'; work.mkdir(mode=0o700)
            acquired=root/'acquired.git'
            verified=mirrors/'verified.git'
            deadline=time.monotonic()+TIMEOUT
            _run(_command(git,'init','--bare','--template=',str(acquired)),helper,root,deadline)
            _run(_fetch_command(git,acquired,repository,pin),helper,root,deadline)
            # Keep shallow transfer metadata separate. Move only the bounded
            # local object store into a new config-free bare staging root.
            # No complete history is claimed; only exact commit/tree/blob bytes.
            objects=acquired/'objects'
            _validate_objects(objects)
            if checkout._git(acquired,['cat-file','-t',pin],16,deadline,git=git).strip()!=b'commit':
                raise checkout.CheckoutError('PIN_NOT_COMMIT')
            _run(_command(git,'init','--bare','--template=',str(verified)),helper,root,deadline)
            shutil.rmtree(verified/'objects')
            objects.rename(verified/'objects')
            registry=root/'registry.json'
            fd=os.open(registry,os.O_WRONLY|os.O_CREAT|os.O_EXCL,0o600)
            with os.fdopen(fd,'w') as stream:
                json.dump({'version':1,'repositories':{repository:{'mirror':'verified.git','commit':pin}}},stream)
            staged=checkout.snapshot(registry,mirrors,work,repository)
            report={k:staged[k] for k in ('repository','commit','tree','files','bytes','inventory_sha256')}
            report.update(status='OK',network_fetch_performed=True,source_executed=False,
                          remote_mutation=False,release_ready=False,history_complete=False)
        return report
    except checkout.CheckoutError as exc:
        return blocked(str(exc))
    except (OSError,ValueError,subprocess.SubprocessError):
        return blocked('IMPORT_FAILED')


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('repository')
    parser.add_argument('pin')
    args=parser.parse_args()
    report=import_pinned(args.repository,args.pin)
    print(json.dumps(report,sort_keys=True))
    return 0 if report['status']=='OK' else 2


if __name__=='__main__':
    raise SystemExit(main())
