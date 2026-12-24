"""Build the portable Python worker from an explicit runtime-only inventory."""
import argparse
import os
from pathlib import Path
import re
import subprocess
import tempfile
from zipfile import ZipFile, ZipInfo

SOURCE = Path(__file__).resolve().parents[1] / 'worker'
MODULES = ('worker', 'experiential', 'optimization', 'route_metrics', 'free_routes', 'tool_runtime', 'tool_forge', 'mesh_router', 'sandbox_runner')


def committed_sources(repo, revision):
    def git(*args):
        return subprocess.check_output(['git', '-C', str(repo), *args], timeout=20)

    if not re.fullmatch(r'[0-9a-f]{40}', revision) or git('cat-file', '-t', revision).strip() != b'commit':
        raise ValueError('Provide a full lowercase Git commit SHA.')
    for module in MODULES:
        path = f'worker/{module}.py'
        entry = git('ls-tree', '-z', revision, '--', path)
        if not entry:
            raise ValueError(f'Worker module missing from Git: {path}')
        description, name = entry.removesuffix(b'\x00').split(b'\t', 1)
        mode, kind, oid = description.split()
        if name != path.encode() or mode != b'100644' or kind != b'blob':
            raise ValueError(f'Worker module is not a regular Git blob: {path}')
        yield module, git('cat-file', 'blob', oid.decode('ascii'))


def write_bundle(handle, sources):
    with ZipFile(handle, 'w') as bundle:
        for module, data in sources:
            name = '__main__' if module == 'worker' else module
            entry = ZipInfo(name + '.py')
            entry.create_system = 3
            entry.external_attr = 0o100644 << 16
            bundle.writestr(entry, data)


def build(destination, *, repo=None, revision=None):
    if (repo is None) != (revision is None):
        raise ValueError('Provide --repo and --revision together.')
    if destination.exists() or destination.is_symlink():
        raise FileExistsError(destination)
    if repo is None:
        sources = ((m, (SOURCE / f'{m}.py').read_bytes()) for m in MODULES)
    else:
        sources = committed_sources(repo, revision)
    fd, temp = tempfile.mkstemp(prefix='.vc-worker-', dir=destination.parent)
    try:
        with os.fdopen(fd, 'w+b') as handle:
            write_bundle(handle, sources)
        os.link(temp, destination)
    finally:
        os.unlink(temp)


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('destination', type=Path)
    parser.add_argument('--repo', type=Path)
    parser.add_argument('--revision')
    options = parser.parse_args()
    try:
        build(options.destination, repo=options.repo, revision=options.revision)
    except (OSError, ValueError, subprocess.SubprocessError) as error:
        parser.exit(1, f'Worker-Paket nicht erstellt: {error}\n')
    if options.revision:
        print(f'Worker-Paket aus exaktem Git-Commit erstellt: {options.revision}')
