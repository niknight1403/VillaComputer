"""Verify a VillaComputer site ZIP against separately obtained release evidence."""
import argparse
import hashlib
import hmac
import io
import json
from pathlib import Path
import re
import subprocess
from zipfile import BadZipFile, ZIP_STORED, ZipFile

from scripts.build_backend_bundle import FILES, git, site_objects

MAX_BYTES = 4 * 1024 * 1024
EXPECTED = {'manifest.json'} | {'site/' + name for name in FILES}


def inspect_bundle(path, expected_sha, expected_revision, *, repo=None):
    if not re.fullmatch(r'[0-9a-f]{64}', expected_sha):
        raise ValueError('Eine vollständige SHA-256-Prüfsumme ist erforderlich.')
    if not re.fullmatch(r'[0-9a-f]{40}', expected_revision):
        raise ValueError('Eine vollständige Commit-ID ist erforderlich.')
    with path.open('rb') as handle:
        raw = handle.read(MAX_BYTES + 1)
    if len(raw) > MAX_BYTES:
        raise ValueError('Das Site-Paket überschreitet 4 MiB.')
    actual_sha = hashlib.sha256(raw).hexdigest()
    if not hmac.compare_digest(actual_sha, expected_sha):
        raise ValueError('Die SHA-256-Prüfsumme stimmt nicht überein.')
    with ZipFile(io.BytesIO(raw)) as archive:
        entries = archive.infolist()
        if len(entries) != len(EXPECTED) or {e.filename for e in entries} != EXPECTED:
            raise ValueError('Unerwartete, doppelte oder fehlende Paketdateien.')
        for entry in entries:
            if (entry.create_system != 3 or entry.external_attr >> 16 != 0o100644
                    or entry.compress_type != ZIP_STORED or entry.flag_bits & 1
                    or entry.file_size != entry.compress_size
                    or not 0 < entry.file_size <= MAX_BYTES):
                raise ValueError('Nicht unterstützter oder zu großer ZIP-Eintrag.')
        if sum(entry.file_size for entry in entries) > MAX_BYTES:
            raise ValueError('Die Paketdateien überschreiten zusammen 4 MiB.')
        if archive.testzip() is not None:
            raise ValueError('Ein ZIP-Eintrag ist beschädigt.')
        manifest_info = archive.getinfo('manifest.json')
        if manifest_info.file_size > 8192:
            raise ValueError('Das Paketmanifest überschreitet 8 KiB.')
        manifest = json.loads(archive.read(manifest_info))
        if manifest != {'commit': expected_revision, 'files': sorted(FILES)}:
            raise ValueError('Commit-ID oder Dateiliste im Paketmanifest stimmt nicht.')
        if repo is not None:
            # Read the expected bytes from the named commit, never the dirty
            # checkout or the archive's self-reported manifest.
            for name, oid in site_objects(repo, expected_revision).items():
                if archive.read('site/' + name) != git(repo, 'cat-file', 'blob', oid):
                    raise ValueError(f'Paketinhalt stimmt nicht mit Git überein: {name}')
    return actual_sha


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('bundle', type=Path)
    parser.add_argument('--sha256', required=True, help='expected digest from a trusted source')
    parser.add_argument('--revision', required=True, help='expected full commit SHA')
    parser.add_argument('--repo', type=Path, help='trusted local Git checkout for content verification')
    args = parser.parse_args()
    try:
        actual = inspect_bundle(args.bundle, args.sha256, args.revision, repo=args.repo)
    except (OSError, ValueError, BadZipFile, RuntimeError, subprocess.SubprocessError) as error:
        parser.exit(1, f'Site-Paket nicht bestätigt: {error}\n')
    if args.repo is None:
        print(f'Site-Paket bestätigt: Commit-Angabe {args.revision}, SHA-256 {actual}, {len(FILES)} Dateien.')
    else:
        print(f'Site-Paket bytegenau gegen Git bestätigt: Commit {args.revision}, SHA-256 {actual}, {len(FILES)} Dateien.')


if __name__ == '__main__':
    main()
