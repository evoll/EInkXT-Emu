#!/usr/bin/env python3
"""Verify a downloaded Codemagic artifact ZIP without publishing or using credentials."""
import argparse
import json
from pathlib import Path, PurePosixPath
import stat
import tempfile
import zipfile

import artifacts
from circleci_artifacts import MAX_MANIFEST, MAX_PACKAGE, MAX_TOTAL


def verify_zip(archive, output, sha, ref):
    expected = artifacts.expected(ref, sha) | {artifacts.MANIFEST}
    if output.exists() or output.is_symlink():
        raise ValueError('Output already exists')
    with zipfile.ZipFile(archive) as z, tempfile.TemporaryDirectory(dir=output.parent) as tmp:
        staged = Path(tmp) / 'verified'
        staged.mkdir()
        entries = {}
        for item in z.infolist():
            name = item.filename
            path = PurePosixPath(name)
            if path.is_absolute() or '..' in path.parts or '\\' in name or ':' in name or '\0' in item.orig_filename:
                raise ValueError('Unsafe ZIP path')
            mode = stat.S_IFMT(item.external_attr >> 16)
            if item.is_dir():
                if mode not in (0, stat.S_IFDIR):
                    raise ValueError('Unsafe ZIP directory')
                continue
            if mode not in (0, stat.S_IFREG) or item.flag_bits & 1:
                raise ValueError('ZIP contains a special or encrypted file')
            basename = path.name
            if basename not in expected or basename in entries:
                raise ValueError('Unexpected or duplicate ZIP package')
            limit = MAX_MANIFEST if basename == artifacts.MANIFEST else MAX_PACKAGE
            if not 0 < item.file_size <= limit:
                raise ValueError('ZIP package size outside limit')
            entries[basename] = item
        if set(entries) != expected or sum(i.file_size for i in entries.values()) > MAX_TOTAL:
            raise ValueError('Incomplete or oversized ZIP package set')
        with z.open(entries[artifacts.MANIFEST]) as stream:
            payload = stream.read(MAX_MANIFEST + 1)
        if len(payload) > MAX_MANIFEST:
            raise ValueError('Manifest too large')
        manifest = json.loads(payload)
        names = expected - {artifacts.MANIFEST}
        if (manifest.get('schema') != 1 or manifest.get('project') != artifacts.PROJECT or
                manifest.get('sha') != sha or manifest.get('ref') != ref or
                set(manifest.get('files', {})) != names):
            raise ValueError('Manifest identity or package set mismatch')
        (staged / artifacts.MANIFEST).write_bytes(payload)
        for name in sorted(names):
            item = entries[name]
            meta = manifest['files'][name]
            if type(meta.get('size')) is not int or meta['size'] != item.file_size:
                raise ValueError('Manifest size mismatch')
            target = staged / name
            with z.open(item) as source, target.open('xb') as dest:
                remaining = item.file_size
                while chunk := source.read(min(1024 * 1024, remaining + 1)):
                    remaining -= len(chunk)
                    if remaining < 0:
                        raise ValueError('ZIP package exceeded declared size')
                    dest.write(chunk)
                if remaining:
                    raise ValueError('Truncated ZIP package')
            if artifacts.info(target) != meta:
                raise ValueError('ZIP package checksum or size mismatch')
        result = artifacts.verify(staged, sha, ref)
        staged.rename(output)
    return result


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('--archive', type=Path, required=True)
    p.add_argument('--output', type=Path, required=True)
    p.add_argument('--sha', required=True)
    p.add_argument('--ref', required=True)
    args = p.parse_args()
    result = verify_zip(args.archive, args.output, args.sha, args.ref)
    print(f"Verified {len(result['files'])} packages; provider build status must be checked separately. No release changes.")


if __name__ == '__main__':
    main()
