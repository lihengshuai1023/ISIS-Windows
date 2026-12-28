"""Publish a Windows-readable index of workflow names and deduplicated sample files."""
import collections
import csv
import hashlib
import io
import json
import sys

from layout import a

sys.path.insert(0, str(a/'tests'))
from copy_samples import entries


def cell(value):
    text = str(value)
    if any(k in text for k in '\t\r\n\0') or len(text) > 32000:
        raise ValueError('Invalid spreadsheet field')
    return "'" + text if text.lstrip().startswith(('=', '+', '-', '@')) else text


def table(root, plan, files):
    refs = json.loads((root/'validation/fixture-sources.json').read_bytes())
    original = collections.defaultdict(list)
    for key, info in sorted(refs.items()):
        sha = info['sha256']
        name = 'samples/fixtures/' + sha[:2] + '/' + sha
        if files.get(name) != [info['size'], sha]:
            raise ValueError('Inconsistent original filename or checksum: ' + key)
        original[name].append(key)
    stream = io.StringIO(newline='')
    dest = csv.writer(stream, delimiter='\t', lineterminator='\r\n')
    dest.writerow(['流程编号', '主命令', '流程内文件名', '盘内路径', '字节数', 'SHA256', '来源文件名或路径'])
    used = set()
    count = 0
    workflows = set()

    def row(case_id, app, target, path, size, digest):
        if path.startswith('samples/fixtures/') and path not in original:
            raise ValueError('No source name for ' + path)
        names = '  |  '.join(original.get(path, [path.removeprefix('samples/')]))
        values = [case_id, app, str(target).replace('/', '\\'), path.replace('/', '\\'), size, digest, names]
        dest.writerow([cell(k) for k in values])

    for case in sorted(plan['cases'], key=lambda c: c['id']):
        for target, path, size, digest in entries(case, files):
            row(case['id'], case['app'], target, path, size, digest)
            used.add(path)
            workflows.add(case['id'])
            count += 1
    samples = {name for name in files if name.startswith('samples/')}
    for path in sorted(samples - used):
        row('', '', '', path, *files[path])
    data = stream.getvalue().encode('utf-8-sig')
    stats = dict(files=len(samples), workflows=len(workflows), inputs=count,
                 used=len(used), sha256=hashlib.sha256(data).hexdigest())
    return data, stats


def write(root, plan, files):
    data, stats = table(root, plan, files)
    (root/'validation/samples.tsv').write_bytes(data)
    print('Sample filenames and workflows', stats, flush=True)
    return stats


def verify(root, plan, release):
    files = json.loads((root/'validation/science-data.json').read_bytes())
    data, stats = table(root, plan, files)
    if stats != release['sample_index'] or data != (root/'validation/samples.tsv').read_bytes():
        raise ValueError('Bundled sample index does not match the sealed plan')
