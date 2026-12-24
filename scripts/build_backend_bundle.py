#!/usr/bin/env python3
"""Package the VillaComputer PHP site from one exact Git commit."""
import argparse
import json
import os
from pathlib import Path
import re
import subprocess
import tempfile
from zipfile import ZIP_STORED, ZipFile, ZipInfo

ROOT = Path(__file__).resolve().parents[1]
SITE = 'villacomputer/backend/site/'
FILES = (
    'api.php', 'index.php', 'lib/auth.php', 'lib/compute.php', 'lib/db.php',
    'lib/enrollment.php', 'lib/infinity_policy.php', 'lib/job_state.php', 'lib/jobs_api.php',
    'lib/optimization_dispatch.php', 'lib/optimization_reviews.php',
    'lib/projects_api.php',
    'lib/router.php', 'lib/schema.php', 'lib/worker_performance.php',
    'nginx/default.conf', 'style.css',
)


def git(repo, *args):
    return subprocess.check_output(['git', '-C', str(repo), *args], timeout=20)


def site_objects(repo, revision):
    if not re.fullmatch(r'[0-9a-f]{40}', revision):
        raise ValueError('Provide a full lowercase commit SHA.')
    if git(repo, 'cat-file', '-t', revision).strip() != b'commit':
        raise ValueError('The object must be a commit.')
    sources = {}
    entries = git(repo, 'ls-tree', '-r', '-z', revision, '--', SITE)
    for entry in entries.split(b'\x00'):
        if not entry:
            continue
        description, path = entry.split(b'\t', 1)
        mode, kind, oid = description.split()
        name = path.decode('utf-8').removeprefix(SITE)
        if name not in FILES or mode != b'100644' or kind != b'blob':
            raise ValueError('Unexpected site entry. Review the committed package inventory.')
        sources[name] = oid.decode('ascii')
    if set(sources) != set(FILES):
        raise ValueError('A required site file is absent.')
    return sources


def build(repo, revision, destination):
    sources = site_objects(repo, revision)
    fd, temp = tempfile.mkstemp(prefix='.vc-bundle-', dir=destination.parent)
    try:
        with os.fdopen(fd, 'w+b') as handle, ZipFile(handle, 'w', compression=ZIP_STORED) as archive:
            for name in sorted(sources):
                entry = ZipInfo('site/' + name)
                entry.create_system = 3
                entry.external_attr = 0o100644 << 16
                archive.writestr(entry, git(repo, 'cat-file', 'blob', sources[name]))
            manifest = ZipInfo('manifest.json')
            manifest.create_system = 3
            manifest.external_attr = 0o100644 << 16
            archive.writestr(manifest, json.dumps({'commit': revision, 'files': sorted(sources)},
                                                  sort_keys=True) + '\n')
        os.link(temp, destination)
    finally:
        os.unlink(temp)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('revision')
    parser.add_argument('destination', type=Path)
    args = parser.parse_args()
    try:
        build(ROOT, args.revision, args.destination)
    except (OSError, ValueError, subprocess.SubprocessError) as error:
        parser.exit(1, f'Backend bundle nicht erstellt: {error}\n')


if __name__ == '__main__':
    main()
