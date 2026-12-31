"""Seal a local independent copy of the full ISIS kit with round 7 checks."""
from pathlib import Path
import json,sys,secrets
from layout import a,repo,build
sys.path.insert(0,str(a/'tests'))
from science_stage import controls,dump,write,SCRIPTS
from inventory import inventory,readplan
from package_identity import filehash,runtime_digest
from terrain_review import IDS,SCENES,PHOTO,TGO

def read(p):
    return json.loads(p.read_bytes())

def prepare(kit,base,g):
    if kit==base or not kit.is_relative_to(repo/'dist') or kit.name!='ISIS-Full-Test' or any((kit/'results').glob('20*')):
        raise ValueError('Separate local copy required')
    plan,_=readplan(kit)
    orig,digest=readplan(base)
    meta=read(kit/'release.json')
    if meta['base_release']!=read(base/'release.json')['id'] or len(inventory(plan))!=2050:
        raise ValueError('Unexpected release')
    v=g/'win149'
    for name in ('validation/isis-tests.exe','validation/cpp-data.zip','validation/class-linux.zip','validation/science-data.json'):
        if filehash(kit/name)!=filehash(base/name):raise ValueError(name)
    apps=sorted((v/'apps').glob('*.exe'))
    if len(apps)!=367 or filehash(v/'pvltest.cpp')!=filehash(a/'tools/pvl_lifetime_test.cpp'):
        raise ValueError('Rebuild terminal apps and PVL checks')
    for p in apps+list((v/'lib').rglob('*.pyd')):
        dest=kit/'bin'/p.name if p in apps else kit/p.relative_to(v)
        if not (base/dest.relative_to(kit)).is_file():raise ValueError(p)
        write(dest,p.read_bytes())
    from python_types import metadata
    metadata(kit/'lib/python3.14/site-packages')
    for target,source in [('bin/isis.dll','isis.dll'),('bin/pvl-check.exe','pvltest.exe'),
                          ('tests/science-checks.exe','science-checks.exe')]:
        write(kit/target,(v/source).read_bytes())
    for name in (*SCRIPTS,'terrain_review'):
        write(kit/'tests'/(name+'.py'),(a/'tests'/(name+'.py')).read_bytes())
    plan['diagnosis']['science_checks']=controls(kit)
    audit=read(g/'impact148.json')
    raw=next((g/'full148').glob('20*/results.jsonl'))
    if read(raw.parent/'run.json')['release']!=audit['release']:raise ValueError('Wrong reference build')
    spec=dict(workflows={},pvl=filehash(kit/'bin/pvl-check.exe'),from_build=audit['release'],
        sources={name:filehash(a/'tools'/name) for name in ('pvl_lifetime.py','pvl_windows.py','pvl_lifetime_test.cpp','terrain_checks.py')},
        raw_signatures={r['id']:r['assertions'] for r in map(json.loads,raw.read_bytes().splitlines()) if r['id'] in (PHOTO,TGO)})
    for key in SCENES:
        p=g/'matrix148final'/(key+'-c.json')
        ref=read(p)
        data=audit['corrected'][key]
        if filehash(p)!=data['reference'] or ref['linux_control']['plan']!=digest:raise ValueError(key)
        streams={}
        for name,item in data['rasters'].items():
            if item['over'] or item.get('special',0):raise ValueError(name)
            streams[name]={k:item[k] for k in ('sha256','samples','types')}
        spec['workflows'][key]=dict(fields=data['checked_fields'],observed=ref['observed'],streams=streams)
    plan['terrain_controls']=spec
    orig['diagnosis']['science_checks']=plan['diagnosis']['science_checks']
    orig['review_ids']+=['CPP-UnitTestImagePolygon','OBJ-ProcessExportPds4']
    orig['terrain_controls']=spec
    if plan!=orig or set(IDS)-{c['id'] for c in inventory(plan)}:raise ValueError('Original controls changed')
    dump(kit/'tests/plan.json',plan)
    write(kit/'tests/terrain-ids.txt',('\r\n'.join(IDS)+'\r\n').encode('ascii'))
    for f in ('Run-Review-13.cmd','Run-Precision.cmd'):
        write(kit/f,(a/'launchers/round7'/f).read_bytes())
    if (kit/'LOCAL-PREVIEW.txt').exists():
        (kit/'LOCAL-PREVIEW.txt').replace(kit.parent/'Local-verification/old-local-preview.txt')
    if (kit/'results/launcher-errors.log').exists():
        (kit/'results/launcher-errors.log').replace(kit.parent/'Local-verification/old-launcher-errors.log')
    if (base/'validation/copy-id.txt').read_bytes()==(kit/'validation/copy-id.txt').read_bytes():
        write(kit/'validation/copy-id.txt',('ISIS native Windows USB copy '+secrets.token_hex(24)+'\n').encode('ascii'))
    from import_audit import audit as imports
    files=[f for folder in ('3rdParty','lib','bin','validation','tests') for f in (kit/folder).rglob('*')
             if f.suffix.lower() in ('.pyd','.exe','.dll') and f.is_file()]
    report=imports(kit,files)
    dump(kit/'validation/native-imports.json',report)
    val=runtime_digest(kit)
    meta.pop('local_overlay',None)
    meta.update(native_pe=report['files'],imports=report['imports'],runtime_sha256=val,
                plan_sha256=readplan(kit)[1],id='isis-10.0.0-asp4-win64-'+val,
                extra_cpp=10,pvl_checks=51,round=7)
    dump(kit/'release.json',meta)
    print(meta['id'],meta['plan_sha256'],report['files'],flush=True)

if __name__=='__main__':
    prepare(*(Path(x).resolve() for x in sys.argv[1:]))
