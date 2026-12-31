"""Prepare an isolated *local* overlay of the frozen sixth validation kit.

The original GoogleTest binary, 2,050 cases, data, raw expected values and
all tolerances must stay unchanged. This does not publish a USB release.
"""
import argparse,json,sys,zipfile
from pathlib import Path
from layout import a,build,w
sys.path.insert(0,str(a/'tests'))
from inventory import readplan,inventory
from package_identity import filehash,runtime_digest
from class_dates import _TAG,KEY
from science_review import POLYGON
from diagnosis import REVIEW,REGRESS

SOURCES=('src/DemRay.h','src/DemCrest.h','tools/terrain_rays.py',
         'src/MercuryHits.inc','src/MercuryCrest.inc','src/ScienceChecks.h',
         'tools/science_checks.py','tools/terrain_unit.cpp','tools/mercury_oracle.cpp')
SCRIPTS=('cpp_trials','cpp_records','class_trials','class_dates','diagnosis','science_review',
         'run_report','run_suite','precision_review','resume')

def controls(root):
    with zipfile.ZipFile(root/'validation/class-linux.zip') as bundle:
        transcript=json.loads(bundle.read('ProcessExportPds4.json'))['text']
    if len(_TAG.findall(transcript))!=25 or len(set(_TAG.findall(transcript)))!=1:
        raise ValueError('Unexpected XML reference')
    return dict(exe=filehash(root/'tests/science-checks.exe'),pds4=transcript,
                original=filehash(root/'validation/isis-tests.exe'),
                library=filehash(root/'bin/isis.dll'),
                inputs=filehash(root/'validation/cpp-data.zip'),
                sources={name:filehash(a/name) for name in SOURCES})

def write(path,data):
    if path.is_symlink() or (path.exists() and path.stat().st_nlink!=1):
        raise ValueError('An isolated copy is required '+str(path))
    temporary=path.with_suffix(path.suffix+'.writing')
    with temporary.open('xb') as f:f.write(data)
    temporary.replace(path)

def dump(path,data):
    write(path,(json.dumps(data,indent=1,ensure_ascii=False,allow_nan=False)+'\n').encode('utf8'))

def manifest(original,kit):
    """Keep the original digests for every unmodified file, including data."""
    from verify_package import entries
    trusted={p.relative_to(original).as_posix():sha for p,sha in entries(original)}
    changed={'LOCAL-PREVIEW.txt','release.json','Run-Precision.cmd','bin/isis.dll',
             'validation/native-imports.json','tests/science-checks.exe','tests/plan.json',
             'tests/precision-ids.txt',*('tests/'+stem+'.py' for stem in SCRIPTS)}
    for name in changed:
        target=kit/name
        if target.is_symlink() or not target.resolve().is_relative_to(kit):
            raise ValueError('Unexpected file location '+name)
        trusted[name]=filehash(target)
    inventory={p.relative_to(kit).as_posix() for p in kit.rglob('*') if p.is_file() and
               p.relative_to(kit).parts[0] not in ('results','work','SHA256SUMS','__pycache__') and
               p.suffix not in ('.pyc','.pyo')}
    if set(trusted)!=inventory:raise ValueError('Unexpected content in the local preview')
    return ''.join(f'{sha}  {name}\n' for name,sha in sorted(trusted.items())).encode('utf8')

def stage(original,kit,library,checks):
    if (kit==original or not kit.is_relative_to(w) or kit==w or kit==w/'install' or
        any(p.is_symlink() for p in (kit/'tests',kit/'bin',kit/'validation'))):
        raise ValueError('Use an independent copy in the local build tree')
    plan,digest=readplan(original)
    meta=json.loads((original/'release.json').read_bytes())
    if (digest!=meta['plan_sha256'] or len(inventory(plan))!=2050 or
        'science_checks' in plan['diagnosis'] or set(plan['review_ids'])!=set(REVIEW+REGRESS)):
        raise ValueError('Expected the complete sixth test plan')
    current,_=readplan(kit)
    if 'science_checks' in current['diagnosis']:
        current['diagnosis'].pop('science_checks')
        if current['review_ids'][-2:]!=[POLYGON,KEY]:raise ValueError('Unexpected selection')
        del current['review_ids'][-2:]
    if plan!=current:raise ValueError('Original cases or baselines have changed')
    if not (kit/'LOCAL-PREVIEW.txt').exists():
        if (kit/'release.json').read_bytes()!=(original/'release.json').read_bytes():
            raise ValueError('Wrong base release')
        if any((kit/'results').glob('20*')):raise ValueError('Must start from a clean test tree')
    for name in ('validation/isis-tests.exe','validation/cpp-data.zip','validation/class-linux.zip',
                 'validation/science-data.json','tests/diagnostic-probe.exe','tests/precision-probe.exe'):
        if filehash(kit/name)!=filehash(original/name):raise ValueError('Changed original input '+name)
    write(kit/'LOCAL-PREVIEW.txt',(
        'Local validation only. Do not distribute. The sixth-release source archives, instructions\r\n'
        'and validation/evidence describe the original release. See release.json for this overlay.\r\n'
        'Original ID '+meta['id']+'\r\n').encode('ascii'))
    write(kit/'bin/isis.dll',library.read_bytes())
    write(kit/'tests/science-checks.exe',checks.read_bytes())
    for stem in SCRIPTS:
        name='tests/'+stem+'.py'
        write(kit/name,(a/name).read_bytes())
    text=(original/'Run-Precision.cmd').read_bytes()
    expected=b'Round 6 - 14 investigations and 4 regression checks'
    if text.count(expected)!=1 or text.count(b'18 / 18')!=2:
        raise ValueError('Unexpected original precision entry point')
    write(kit/'Run-Precision.cmd',text.replace(expected,b'Local - 16 investigations and 4 regression checks')
          .replace(b'18 / 18',b'20 / 20'))
    plan['diagnosis']['science_checks']=controls(kit)
    plan['review_ids']+=[POLYGON,KEY]
    write(kit/'tests/precision-ids.txt',('\r\n'.join(plan['review_ids'])+'\r\n').encode('ascii'))
    dump(kit/'tests/plan.json',plan)
    new_plan,digest=readplan(kit)
    if new_plan!=plan or inventory(new_plan)!=inventory(readplan(original)[0]):
        raise ValueError('Changed primary test plan')
    from import_audit import audit
    files=[file for folder in ('3rdParty','lib','bin','validation','tests')
           for file in (kit/folder).rglob('*') if file.suffix.lower() in ('.pyd','.exe','.dll') and file.is_file()]
    imports=audit(kit,files)
    dump(kit/'validation/native-imports.json',imports)
    value=runtime_digest(kit)
    meta.update(local_overlay=True,base_release=meta['id'],native_pe=imports['files'],
                imports=imports['imports'],runtime_sha256=value,plan_sha256=digest,
                id='isis-10.0.0-asp4-win64-'+value,extra_cpp=5)
    dump(kit/'release.json',meta)
    write(kit/'SHA256SUMS',manifest(original,kit))
    print(meta['id'],digest,imports['files'],flush=True)
    return meta

if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('original',type=Path)
    p.add_argument('copy',type=Path)
    p.add_argument('library',type=Path)
    p.add_argument('--checks',type=Path,default=build/'science-checks/win64/science-checks.exe')
    args=p.parse_args()
    stage(args.original.resolve(),args.copy.resolve(),args.library.resolve(),args.checks.resolve())
