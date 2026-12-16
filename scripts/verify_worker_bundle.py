"""Verify the exact portable VillaComputer worker without running its code."""
import argparse
import hashlib
import hmac
from io import BytesIO
from pathlib import Path
import re
import subprocess

from scripts.build_worker import committed_sources, write_bundle

MAX_WORKER_BYTES = 1024 * 1024


def verify_worker(path, expected_sha, repo, revision):
    if not re.fullmatch(r'[0-9a-f]{64}', expected_sha):
        raise ValueError('Eine vollständige SHA-256-Prüfsumme ist erforderlich.')
    with path.open('rb') as handle:
        raw = handle.read(MAX_WORKER_BYTES + 1)
    if len(raw) > MAX_WORKER_BYTES:
        raise ValueError('Worker-Paket größer als 1 MiB.')
    actual_sha = hashlib.sha256(raw).hexdigest()
    if not hmac.compare_digest(actual_sha, expected_sha):
        raise ValueError('Worker-Prüfsumme stimmt nicht überein.')
    reference = BytesIO()
    write_bundle(reference, committed_sources(repo, revision))
    # Compare canonical bytes, including ZIP inventory and metadata. No
    # extraction, decompression or execution of the supplied worker.
    if reference.getvalue() != raw:
        raise ValueError('Worker-Paket stimmt nicht bytegenau mit Git überein.')
    return actual_sha


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('bundle', type=Path)
    parser.add_argument('--repo', required=True, type=Path)
    parser.add_argument('--revision', required=True)
    parser.add_argument('--sha256', required=True)
    args = parser.parse_args()
    try:
        actual = verify_worker(args.bundle, args.sha256, args.repo, args.revision)
    except (OSError, ValueError, subprocess.SubprocessError) as error:
        parser.exit(1, f'Worker-Paket nicht bestätigt: {error}\n')
    print(f'Worker-Paket bytegenau gegen Git bestätigt: Commit {args.revision}, SHA-256 {actual}.')


if __name__ == '__main__':
    main()
