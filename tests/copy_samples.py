"""Copy one workflow's named input files without running ISIS or modifying the kit."""
import argparse
import hashlib
import json
from pathlib import Path, PurePosixPath
import re
import shutil
import sys
from contextlib import suppress

ROOT = Path(__file__).resolve().parents[1]


def relative(name):
    parts = name.split('/')
    reserved = r'(?i)(?:con|prn|aux|nul|com[1-9¹²³]|lpt[1-9¹²³])(?:\..*)?'
    if any(not s or s.endswith((' ', '.')) or re.search(r'[\0-\x1f\\:*?"<>|]', s)
           or re.fullmatch(reserved, s) for s in parts):
        raise ValueError('Not a relative Windows filename: ' + name)
    return PurePosixPath(name)


def entries(case, files):
    used = set()
    for name, ref in sorted(case.get('inputs', {}).items()):
        target = relative(name)
        if name.casefold() in used:
            raise ValueError('Duplicate destination: ' + name)
        used.add(name.casefold())
        if not ref.startswith('@samples@/'):
            raise ValueError('Expected a bundled test input: ' + ref)
        source = 'samples/' + relative(ref[len('@samples@/'):]).as_posix()
        if source not in files:
            raise ValueError('Missing sample in the data inventory: ' + source)
        size, digest = files[source]
        if not isinstance(size, int) or size < 0 or not re.fullmatch('[0-9a-f]{64}', digest):
            raise ValueError('Bad sample record: ' + source)
        yield target, source, size, digest


def inputs(root, case_id):
    release = json.loads((root/'release.json').read_bytes())

    def read(path, digest):
        data = (root/path).read_bytes()
        if hashlib.sha256(data).hexdigest() != digest:
            raise ValueError('Run Verify-Package.cmd to check ' + path)
        return json.loads(data)

    plan = read('tests/plan.json', release['plan_sha256'])
    cases = [c for c in plan['cases'] if c['id'] == case_id]
    if len(cases) != 1 or not cases[0].get('inputs'):
        raise ValueError('Choose a test ID from validation/samples.tsv')
    files = read('validation/science-data.json', release['science_data']['sha256'])
    return list(entries(cases[0], files))


def copy(root, case_id, destination):
    rows = inputs(root, case_id)
    dest = destination.resolve()
    if dest.is_relative_to(root) and not dest.is_relative_to(root/'work'):
        raise ValueError('Inside the kit, use a new directory under work')
    if dest.exists() or destination.is_symlink():
        raise FileExistsError('Choose a new folder: ' + str(dest))
    total = sum(row[2] for row in rows)
    if shutil.disk_usage(dest.parent).free < total:
        raise OSError('Insufficient disk space for the selected samples')
    # Only touch files created during this request. The input path and digest
    # come from the sealed plan and science inventory, never from the CLI.
    dest.mkdir()
    created = []
    dirs = {dest}
    try:
        for name, source, size, digest in rows:
            path = (root/source).resolve(strict=True)
            if not path.is_relative_to(root/'samples') or path.stat().st_size != size:
                raise ValueError('Invalid sample: ' + source)
            target = dest/name
            target.parent.mkdir(exist_ok=True, parents=True)
            dirs.update(dest/parent for parent in name.parents)
            with path.open('rb') as src, target.open('xb') as output:
                created.append(target)
                shutil.copyfileobj(src, output, 1024 * 1024)
            with target.open('rb') as check:
                if hashlib.file_digest(check, 'sha256').hexdigest() != digest:
                    raise ValueError('Sample does not match the release: ' + source)
    except BaseException:
        for file in created:
            with suppress(OSError):
                file.unlink()
        for folder in sorted(dirs, key=lambda item: len(item.parts), reverse=True):
            with suppress(OSError):
                folder.rmdir()
        raise
    return len(rows), total


def main():
    # Isolated Python ignores PYTHONUTF8. Redirection on Windows can otherwise
    # select a legacy code page that cannot represent the output directory.
    for stream in (sys.stdout, sys.stderr):
        if hasattr(stream, 'reconfigure'):
            stream.reconfigure(encoding='utf-8', errors='backslashreplace')
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('case_id', help='Test ID from validation/samples.tsv')
    p.add_argument('folder', type=Path, help='New output directory in an existing folder')
    args = p.parse_args()
    try:
        count, size = copy(ROOT, args.case_id, args.folder)
    except (ValueError, KeyError, OSError) as exc:
        p.exit(1, 'Cannot copy samples: ' + str(exc) + '\n')
    print('Verified', count, 'file' if count == 1 else 'files', 'in', args.folder.resolve(), f'({size} bytes)')


if __name__ == '__main__':
    main()
