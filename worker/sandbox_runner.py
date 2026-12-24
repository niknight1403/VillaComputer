"""Bounded, opt-in, offline development checks. Never execute on the host as fallback.

First supported profiles use the system Python only. The runner is deliberately
not a general command runner or dependency installer. The project is copied by
file descriptor into a temporary snapshot, and never mounted directly writable.
"""
import errno
import hashlib
import os
import platform
import selectors
import signal
import stat
import struct
import subprocess
import tempfile
import time

BWRAP = '/usr/bin/bwrap'
PRLIMIT = '/usr/bin/prlimit'
PYTHON = '/usr/bin/python3'
MAX_ENTRIES = 5000
MAX_DEPTH = 20
MAX_SOURCE_BYTES = 32 * 1024 * 1024
MAX_FILE_BYTES = 2 * 1024 * 1024
MAX_OUTPUT_BYTES = 256 * 1024
TIMEOUT_SECONDS = 40
PREFLIGHT_SECONDS = 8
SKIP = {'node_modules', 'vendor', 'build', 'dist', '__pycache__', 'target', 'venv'}
SECRET_EXT = ('.pem', '.key', '.p12', '.pfx', '.jks', '.keystore')
READY = b'VC_SANDBOX_READY_v1\n'

# Fixed code, not interpolated from the job or supplied by the repository.
PREFLIGHT = '''import os, socket
if os.geteuid() == 0: raise SystemExit(80)
if os.path.exists('/home'): raise SystemExit(81)
if os.path.exists('/etc/shadow'): raise SystemExit(82)
if not set(os.environ) <= {'PATH', 'HOME', 'TMPDIR', 'LANG', 'LC_CTYPE', 'PWD'}: raise SystemExit(83)
# Bubblewrap itself writes PWD after --clearenv; allow only the fixed
# sandbox directory, never a host path. Also verify the actual cwd.
if os.environ.get('PWD', '/project') != '/project': raise SystemExit(84)
if os.getcwd() != '/project': raise SystemExit(85)
try:
    socket.socket()
except PermissionError:
    pass
else:
    raise SystemExit(90)
try:
    pid = os.fork()
except PermissionError:
    pass
else:
    if pid == 0:
        os._exit(91)
    os.waitpid(pid, 0)
    raise SystemExit(92)
for location, exit_code in (('/project/.vc-write-probe', 93), ('/.vc-write-probe', 94)):
    try:
        open(location, 'wb').close()
    except OSError:
        pass
    else:
        raise SystemExit(exit_code)
try:
    with open('/tmp/.vc-write-probe', 'wb') as handle:
        handle.write(b'probe')
    os.unlink('/tmp/.vc-write-probe')
except OSError:
    raise SystemExit(95)
print('VC_SANDBOX_READY_v1')
'''
PROFILES = {
    'python-unittest': '''import sys, unittest
sys.path.insert(0, '/project')
suite = unittest.defaultTestLoader.discover('/project/tests')
if suite.countTestCases() < 1:
    raise SystemExit(5)
result = unittest.TextTestRunner(verbosity=1).run(suite)
raise SystemExit(0 if result.testsRun > 0 and result.wasSuccessful() else 1)
''',
    'python-syntax': '''import hashlib, os, struct
from pathlib import Path
root = Path('/project')
files = sorted((p for p in root.rglob('*') if p.is_file()),
               key=lambda p: os.fsencode(p.relative_to(root).as_posix()))
syntax_files = 0
syntax_failed = False
source_bytes = 0
digest = hashlib.sha256(b'VC_FILTERED_SNAPSHOT_v1\\0')
for path in files:
    relative = path.relative_to(root).as_posix()
    name = os.fsencode(relative)
    data = path.read_bytes()
    digest.update(struct.pack('>I', len(name)))
    digest.update(name)
    digest.update(struct.pack('>Q', len(data)))
    digest.update(hashlib.sha256(data).digest())
    source_bytes += len(data)
    if relative.endswith('.py'):
        try:
            compile(data, str(path), 'exec')
        except SyntaxError:
            syntax_failed = True
        syntax_files += 1
if not syntax_files:
    raise SystemExit(5)
print('VC_SYNTAX_FAILURE_v1' if syntax_failed else 'VC_SYNTAX_PROOF_v1',
      syntax_files, len(files), source_bytes, digest.hexdigest())
raise SystemExit(6 if syntax_failed else 0)
''',
}


# Internal-only semantic proof of one audited function and exact one-line patch.
# No supplied test source, whole-module import, tool probes, or generic exec path.
FORGE_SOURCE_OLD = 'a17ad644bc54bed529a8465df1b957640b8ac82a0085c5074051f2d0a8281f1d'
FORGE_SOURCE_NEW = 'ac842db64c124033c4cd353cd0fd90ff93ede0882fc89f086cdbab573cf57e20'
FORGE_REGRESSION = '''
import ast, hashlib, os, struct, tempfile, time
from pathlib import Path
root = Path('/project')
source = (root/'worker/tool_forge.py').read_bytes()
sha = hashlib.sha256(source).hexdigest()
old = 'a17ad644bc54bed529a8465df1b957640b8ac82a0085c5074051f2d0a8281f1d'
new = 'ac842db64c124033c4cd353cd0fd90ff93ede0882fc89f086cdbab573cf57e20'
if sha not in (old,new): raise SystemExit(70)
# Only this known source version's literal scan constants and audited function.
tree = ast.parse(source)
names = {'MAX_DEPTH','MAX_ENTRIES','MAX_DIRS','SKIP','MANIFESTS','EXTENSIONS'}
scope = {'os':os,'Path':Path,'time':time}
for node in tree.body:
    if isinstance(node,ast.Assign) and len(node.targets)==1 and isinstance(node.targets[0],ast.Name):
        name = node.targets[0].id
        if name in names: scope[name] = ast.literal_eval(node.value)
if not names <= scope.keys(): raise SystemExit(71)
functions = [node for node in tree.body if isinstance(node,ast.FunctionDef) and node.name == '_scanned_stacks']
if len(functions)!=1 or functions[0].decorator_list: raise SystemExit(72)
exec(compile(ast.Module(body=functions,type_ignores=[]),'<audited-scanner>','exec'),scope)
scan = scope['_scanned_stacks']
if scope['MAX_DEPTH'] != (8 if sha==old else 12): raise SystemExit(73)
if scope['MAX_ENTRIES']!=4000 or scope['MAX_DIRS']!=160: raise SystemExit(74)
# Verify actual tree plus independently demonstrate bounded depth and no symlink walk.
stacks,truncated = scan(root,root,time.monotonic()+5)
with tempfile.TemporaryDirectory(dir='/tmp') as tmp:
    base=Path(tmp)
    deep=base/'deep'; deep.mkdir()
    target=deep
    for _ in range(scope['MAX_DEPTH']+1):
        target=target/'d'; target.mkdir()
    (target/'Cargo.toml').touch()
    found,limited=scan(deep,deep,time.monotonic()+5)
    if not limited or 'rust' in found: raise SystemExit(75)
    outside=base/'outside'; outside.mkdir(); (outside/'Cargo.toml').touch()
    safe=base/'safe'; safe.mkdir(); (safe/'escape').symlink_to(outside,target_is_directory=True)
    found,limited=scan(safe,safe,time.monotonic()+5)
    if limited or 'rust' in found: raise SystemExit(76)
    wide=base/'wide'; wide.mkdir()
    for i in range(scope['MAX_DIRS']+1): (wide/str(i)).mkdir()
    found,limited=scan(wide,wide,time.monotonic()+5)
    if not limited: raise SystemExit(77)
if sha==old:
    if not truncated or 'kotlin' in stacks: raise SystemExit(78)
else:
    if truncated or 'kotlin' not in stacks or 'android' not in stacks: raise SystemExit(79)
files = sorted((p for p in root.rglob('*') if p.is_file()),
               key=lambda p: os.fsencode(p.relative_to(root).as_posix()))
digest=hashlib.sha256(b'VC_FILTERED_SNAPSHOT_v1\\0')
total=syntax_files=0
for path in files:
    name=os.fsencode(path.relative_to(root).as_posix())
    data=path.read_bytes()
    digest.update(struct.pack('>I',len(name))); digest.update(name)
    digest.update(struct.pack('>Q',len(data))); digest.update(hashlib.sha256(data).digest())
    total+=len(data); syntax_files+=int(path.suffix=='.py')
print('VC_FORGE_FAILURE_v1' if sha==old else 'VC_FORGE_PROOF_v1',
      syntax_files,len(files),total,digest.hexdigest())
raise SystemExit(7 if sha==old else 0)
'''


class InputLimit(Exception):
    pass


class InvalidProject(Exception):
    pass


def _project_parts(project):
    if (not isinstance(project, str) or not project or len(project) > 1024
            or '\x00' in project or os.path.isabs(project)):
        raise InvalidProject()
    if project == '.':
        return []
    parts = project.split('/')
    if any(part in ('', '.', '..') for part in parts) or len(parts) > MAX_DEPTH:
        raise InvalidProject()
    return parts


def _open_project(base, project):
    # The operator's base is trusted configuration; each job path component is
    # opened relative to its parent fd with NOFOLLOW. No check/use path race.
    parts = _project_parts(project)
    flags = os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW | os.O_CLOEXEC
    fd = os.open(os.path.realpath(base), flags)
    try:
        for part in parts:
            child = os.open(part, flags, dir_fd=fd)
            os.close(fd)
            fd = child
        return fd
    except BaseException:
        os.close(fd)
        raise


def _skip(name):
    return (name.startswith('.') or name.lower() in SKIP
            or name.lower().endswith(SECRET_EXT)
            or name.lower() in {'credentials.json', 'secrets.json'})


def _manifest_evidence(manifest):
    """Deterministic content digest for exactly the regular files copied.

    Frame path lengths and byte counts to avoid ambiguous separators. This is
    not a Git tree hash (original modes and intentionally excluded files differ).
    """
    digest = hashlib.sha256(b'VC_FILTERED_SNAPSHOT_v1\0')
    source_bytes = 0
    python_files = 0
    for path in sorted(manifest, key=os.fsencode):
        path_bytes = os.fsencode(path)
        size, content_sha256 = manifest[path]
        digest.update(struct.pack('>I', len(path_bytes)))
        digest.update(path_bytes)
        digest.update(struct.pack('>Q', size))
        digest.update(bytes.fromhex(content_sha256))
        source_bytes += size
        python_files += int(path.endswith('.py'))
    return {'source_files':len(manifest), 'source_bytes':source_bytes,
            'source_sha256':digest.hexdigest(), 'syntax_files':python_files}


def expected_git_snapshot(manifest):
    """Derive expected filtered bytes from a verified Git object manifest."""
    if not isinstance(manifest, dict):
        raise InvalidProject()
    selected = {}
    for path, evidence in manifest.items():
        parts = _project_parts(path)
        if not parts or any(_skip(part) for part in parts):
            continue
        selected[path] = evidence
    return _manifest_evidence(selected)


def _snapshot(fd, destination, budget, depth=0, prefix=''):
    if depth > MAX_DEPTH:
        raise InputLimit()
    with os.scandir(fd) as entries:
        for entry in entries:
            budget['entries'] += 1
            if budget['entries'] > MAX_ENTRIES:
                raise InputLimit()
            name = entry.name
            relative = prefix + name
            if _skip(name):
                continue
            info = entry.stat(follow_symlinks=False)
            output = os.path.join(destination, name)
            if stat.S_ISDIR(info.st_mode):
                child = os.open(name, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW | os.O_CLOEXEC,
                                dir_fd=fd)
                try:
                    os.mkdir(output, 0o700)
                    _snapshot(child, output, budget, depth + 1, relative + '/')
                finally:
                    os.close(child)
            elif stat.S_ISREG(info.st_mode):
                child = os.open(name, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK | os.O_CLOEXEC,
                                dir_fd=fd)
                with os.fdopen(child, 'rb') as handle:
                    actual = os.fstat(handle.fileno())
                    # Reject hardlink aliases and file-type swaps, including devices/FIFOs.
                    if not stat.S_ISREG(actual.st_mode) or actual.st_nlink != 1:
                        raise InvalidProject()
                    if actual.st_size > MAX_FILE_BYTES:
                        raise InputLimit()
                    data = handle.read(MAX_FILE_BYTES + 1)
                    if len(data) > MAX_FILE_BYTES or budget['bytes'] + len(data) > MAX_SOURCE_BYTES:
                        raise InputLimit()
                    # A moving source cannot be bound to a reliable result.
                    end = os.fstat(handle.fileno())
                    if (actual.st_size, actual.st_mtime_ns, actual.st_ctime_ns) != (
                            end.st_size, end.st_mtime_ns, end.st_ctime_ns) or len(data) != end.st_size:
                        raise InvalidProject()
                with open(output, 'xb') as copy:
                    copy.write(data)
                budget['files'] += 1
                budget['bytes'] += len(data)
                if 'manifest' in budget:
                    budget['manifest'][relative] = (len(data), hashlib.sha256(data).hexdigest())
            # Symlinks and special files are intentionally never copied.


def _trusted_system_file(path):
    actual = os.path.realpath(path)
    if not actual.startswith('/usr/bin/'):
        return None
    try:
        info = os.stat(actual)
        if (not stat.S_ISREG(info.st_mode) or info.st_mode & (stat.S_ISUID | stat.S_ISGID)
                or not os.access(actual, os.X_OK)):
            return None
        # Operator-installed, not changeable by this unprivileged worker. The
        # owner may be remapped by a container; do not rely on PATH or uid=0 only.
        for candidate in (actual, '/usr/bin', '/usr'):
            item = os.stat(candidate)
            if item.st_uid == os.geteuid() or item.st_mode & 0o022 or os.access(candidate, os.W_OK):
                return None
        return actual
    except OSError:
        return None


def _trusted_runtime_dirs():
    try:
        for path in ('/usr/lib', '/usr/lib64'):
            if path.endswith('lib64') and not os.path.isdir(path):
                continue
            item = os.stat(path)
            if (not stat.S_ISDIR(item.st_mode) or item.st_uid == os.geteuid()
                    or item.st_mode & 0o022 or os.access(path, os.W_OK)):
                return False
        return True
    except OSError:
        return False


def _seccomp_program():
    """Classic BPF: deny process/thread creation and sockets after sandbox setup.

    This is a supplemental bound for the deliberately single-process profiles,
    not a substitute for kernel namespaces. Unknown architectures fail closed.
    """
    machine = platform.machine().lower()
    if machine in ('x86_64', 'amd64'):
        arch = 0xc000003e
        denied = (41, 53, 56, 57, 58, 272, 308, 425, 426, 427, 435)
    elif machine in ('aarch64', 'arm64'):
        arch = 0xc00000b7
        denied = (97, 198, 199, 220, 268, 425, 426, 427, 435)
    else:
        return None
    # struct sock_filter: code,u8 jt,u8 jf,u32 k in native endian.
    kill, allow = 0x80000000, 0x7fff0000
    reject = 0x00050000 | errno.EPERM
    code = [
        (0x20, 0, 0, 4),  # Load audit architecture.
        (0x15, 1, 0, arch), (0x06, 0, 0, kill),
        (0x20, 0, 0, 0),  # Load syscall number.
        (0x45, 0, 1, 0x40000000), (0x06, 0, 0, kill),  # x32 ABI bypass.
    ]
    for number in denied:
        code.extend(((0x15, 0, 1, number), (0x06, 0, 0, reject)))
    code.append((0x06, 0, 0, allow))
    return b''.join(struct.pack('=HBBI', *line) for line in code)


def _command(snapshot, python, bwrap, prlimit, fd, code):
    command = [prlimit, '--as=536870912:536870912', '--cpu=30:30',
               '--fsize=8388608:8388608', '--nofile=64:64', '--core=0:0', '--',
               bwrap, '--unshare-all', '--unshare-user', '--disable-userns',
               '--uid', str(os.geteuid()), '--gid', str(os.getegid()),
               '--die-with-parent', '--new-session', '--cap-drop', 'ALL',
               '--ro-bind', '/usr/lib', '/usr/lib', '--symlink', 'usr/lib', '/lib']
    if os.path.isdir('/usr/lib64'):
        command.extend(('--ro-bind', '/usr/lib64', '/usr/lib64', '--symlink', 'usr/lib64', '/lib64'))
    command.extend(('--ro-bind', python, python, '--dev', '/dev', '--proc', '/proc',
                    '--size', str(16 * 1024 * 1024), '--tmpfs', '/tmp',
                    '--ro-bind', snapshot, '/project', '--chdir', '/project',
                    '--clearenv', '--setenv', 'PATH', '/usr/bin', '--setenv', 'HOME', '/tmp',
                    '--setenv', 'TMPDIR', '/tmp', '--setenv', 'LANG', 'C',
                    '--remount-ro', '/dev', '--remount-ro', '/proc', '--remount-ro', '/',
                    '--seccomp', str(fd), '--', python, '-I', '-B', '-c', code))
    return command


def _collect(command, fd, timeout, *, preflight=False):
    """Count/hash a bounded stream; never return untrusted stdout/stderr."""
    process = subprocess.Popen(command, env={'PATH': '/usr/bin', 'LANG': 'C'},
                               cwd='/', stdin=subprocess.DEVNULL, stdout=subprocess.PIPE,
                               stderr=subprocess.STDOUT, close_fds=True, pass_fds=(fd,),
                               start_new_session=True)
    digest = hashlib.sha256()
    count = 0
    probe = b''
    status = 'OK'
    deadline = time.monotonic() + timeout
    try:
        with selectors.DefaultSelector() as selector:
            selector.register(process.stdout, selectors.EVENT_READ)
            while True:
                remaining = deadline - time.monotonic()
                if remaining <= 0 or not selector.select(remaining):
                    status = 'TIMEOUT'
                    break
                data = os.read(process.stdout.fileno(), min(8192, MAX_OUTPUT_BYTES + 1 - count))
                if not data:
                    break
                keep = data[:MAX_OUTPUT_BYTES - count]
                digest.update(keep)
                count += len(keep)
                if preflight:
                    probe += keep  # Only the fixed, operator-provided preflight script.
                if len(data) > len(keep):
                    status = 'OUTPUT_LIMIT'
                    break
        if status == 'OK':
            try:
                process.wait(timeout=max(0.01, deadline - time.monotonic()))
            except subprocess.TimeoutExpired:
                status = 'TIMEOUT'
        if status == 'OK' and process.returncode != 0:
            status = 'FAILED'
    finally:
        if process.poll() is None:
            # Kill bwrap and its launcher. --die-with-parent and PID namespace
            # teardown ensure the sandbox command has no surviving process tree.
            try:
                os.killpg(process.pid, signal.SIGKILL)
            except ProcessLookupError:
                pass
        process.stdout.close()
        process.wait(timeout=3)
    return {'status': status, 'exit_code': process.returncode, 'output_bytes': count,
            'output_sha256': digest.hexdigest()}, probe


def _preflight_reason(report, probe):
    """Classify fixed preflight errors only; never return raw stdout/stderr."""
    if report.get('status') in ('TIMEOUT', 'OUTPUT_LIMIT'):
        return report['status']
    codes = {80:'UNEXPECTED_ROOT_UID',81:'VISIBLE_HOME',82:'VISIBLE_SHADOW',83:'UNEXPECTED_ENVIRONMENT',84:'PWD_MISMATCH',85:'CWD_MISMATCH',90:'SOCKET_NOT_BLOCKED',91:'FORK_NOT_BLOCKED',92:'FORK_NOT_BLOCKED',93:'PROJECT_WRITABLE',94:'ROOT_WRITABLE',95:'SCRATCH_NOT_WRITABLE'}
    if report.get('exit_code') in codes: return codes[report['exit_code']]
    text = probe.lower()
    if b'unknown option' in text or b'unrecognized option' in text or b'invalid option' in text:
        return 'BWRAP_OPTION_UNSUPPORTED'
    if b'operation not permitted' in text or b'permission denied' in text:
        return 'ISOLATION_PERMISSION_DENIED'
    if b'no such file or directory' in text or b'cannot find' in text:
        return 'RUNTIME_PATH_MISSING'
    if b'assertionerror' in text or report.get('exit_code') in (90, 91, 92, 93):
        return 'ISOLATION_INVARIANT_FAILED'
    return 'ISOLATION_PREFLIGHT_FAILED'


def run_profile(profile, project='.', base=None, *, expected_snapshot=None, _forge_regression=False):
    """Execute a fixed profile only if explicit opt-in and preflight pass."""
    started = time.monotonic()
    def finish(status, **extra):
        return {'status': status, 'profile': profile if isinstance(profile, str) and profile in PROFILES else None,
                'duration_ms': round((time.monotonic() - started) * 1000), **extra}
    if not isinstance(profile, str) or profile not in PROFILES:
        return finish('INVALID_PROFILE')
    if _forge_regression and (profile != 'python-syntax' or expected_snapshot is None or os.environ.get('VC_FORGE_REGRESSION_ENABLE') != '1'):
        return finish('INVALID_PROFILE')
    if expected_snapshot is not None and profile != 'python-syntax':
        return finish('INVALID_PROFILE')
    if os.environ.get('VC_SANDBOX_ENABLE') != '1':
        return finish('BLOCKED_OPT_IN')
    try:
        _project_parts(project)
    except InvalidProject:
        return finish('OUTSIDE_WORKSPACE')
    base = base or os.environ.get('VC_WORKSPACE')
    if not base:
        return finish('OUTSIDE_WORKSPACE')
    if platform.system() != 'Linux' or os.geteuid() == 0:
        return finish('SANDBOX_UNAVAILABLE', detail='Requires an unprivileged Linux worker')
    filters = _seccomp_program()
    try:
        binaries = [_trusted_system_file(path) for path in (PYTHON, BWRAP, PRLIMIT)]
    except OSError:
        binaries = []
    if not filters or not binaries or not all(binaries) or not _trusted_runtime_dirs():
        return finish('SANDBOX_UNAVAILABLE', detail='Trusted system toolchain or architecture unavailable')
    try:
        root_fd = _open_project(base, project)
    except (OSError, InvalidProject):
        return finish('NOT_A_DIRECTORY')
    budget = {'files': 0, 'entries': 0, 'bytes': 0}
    if expected_snapshot is not None:
        budget['manifest'] = {}
    try:
        with tempfile.TemporaryDirectory(prefix='vc-sandbox-', dir='/tmp') as snapshot:
            try:
                _snapshot(root_fd, snapshot, budget)
            except InputLimit:
                return finish('INPUT_LIMIT')
            except (InvalidProject, OSError):
                return finish('FAILED', detail='Cannot safely snapshot project')
            binding = {}
            if expected_snapshot is not None:
                actual = _manifest_evidence(budget['manifest'])
                if actual != expected_snapshot:
                    return finish('SOURCE_MISMATCH', source_binding_verified=False)
                binding = {**actual, 'source_binding_verified':True}
            try:
                with tempfile.TemporaryFile(dir='/tmp') as seccomp:
                    seccomp.write(filters)
                    seccomp.flush()
                    seccomp.seek(0)
                    cmd = _command(snapshot, *binaries, seccomp.fileno(), PREFLIGHT)
                    check, probe = _collect(cmd, seccomp.fileno(), PREFLIGHT_SECONDS, preflight=True)
                    if check['status'] != 'OK' or probe != READY:
                        return finish('SANDBOX_UNAVAILABLE', reason=_preflight_reason(check, probe),
                                      detail='Isolation preflight failed; no repository code executed')
                    seccomp.seek(0)
                    cmd = _command(snapshot, *binaries, seccomp.fileno(), FORGE_REGRESSION if _forge_regression else PROFILES[profile])
                    result, _ = _collect(cmd, seccomp.fileno(), TIMEOUT_SECONDS)
                    status = result.pop('status')
                    if expected_snapshot is not None:
                        # The isolated fixed syntax command hashes the exact bytes
                        # it compiled from the read-only mount and emits a single
                        # fixed-format receipt. Compare the bounded stream hash
                        # rather than returning raw output from the sandbox.
                        receipt = ('VC_SYNTAX_PROOF_v1 {syntax_files} {source_files} '
                                   '{source_bytes} {source_sha256}\n').format(**actual).encode('ascii')
                        if _forge_regression:
                            receipt = receipt.replace(b'VC_SYNTAX_PROOF_v1',b'VC_FORGE_PROOF_v1',1)
                        native_match = (status == 'OK' and actual['syntax_files'] > 0
                                        and result['output_bytes'] == len(receipt)
                                        and result['output_sha256'] == hashlib.sha256(receipt).hexdigest())
                        failure_receipt = receipt.replace(b'VC_SYNTAX_PROOF_v1', b'VC_SYNTAX_FAILURE_v1', 1)
                        binding['sandbox_syntax_failure_verified'] = (
                            status == 'FAILED' and result['exit_code'] == 6 and actual['syntax_files'] > 0
                            and result['output_bytes'] == len(failure_receipt)
                            and result['output_sha256'] == hashlib.sha256(failure_receipt).hexdigest())
                        if _forge_regression:
                            receipt_failure=receipt.replace(b'VC_FORGE_PROOF_v1',b'VC_FORGE_FAILURE_v1',1)
                            binding['forge_defect_verified']=(status=='FAILED' and result['exit_code']==7
                                and result['output_bytes']==len(receipt_failure)
                                and result['output_sha256']==hashlib.sha256(receipt_failure).hexdigest())
                            binding['forge_regression_verified']=native_match
                            binding['sandbox_syntax_failure_verified']=False
                        binding['sandbox_content_verified'] = native_match and not _forge_regression
                        if status == 'OK' and not native_match:
                            status = 'SOURCE_MISMATCH'
                    return finish(status, sandbox='bubblewrap', isolation_preflight='PASS',
                                  **{'source_files':budget['files'], 'source_bytes':budget['bytes'], **binding}, **result)
            except (OSError, subprocess.SubprocessError):
                return finish('SANDBOX_UNAVAILABLE', detail='Isolated process could not be completed')
    except OSError:
        return finish('FAILED', detail='Cannot create private scratch directory')
    finally:
        os.close(root_fd)
