"""Attach the complete set of standalone unitTest binaries and Linux transcripts."""
from layout import *
from object_build import inventory,object_root,portable
from object_probe import profile
from inventory import signature
from package_identity import filehash
from class_compare import checksum
import shutil,zipfile,math,collections
def read(path):return json.loads(path.read_bytes())
def attach(root,plan,host):
    val=root/'validation'
    ready=object_root/'ready/validation'
    source=read(ready/'class-index.json')
    inputs=source['cases']
    classes=inventory()
    if set(inputs)!=set(classes):raise ValueError('Class test inventory changed')
    compiled=val/'class-bin'
    compiled.mkdir()
    for name in ('class-index.json','class-fixtures.zip'):shutil.copy2(ready/name,val/name)
    shutil.copytree(ready/'class-data',val/'class-data')
    config=profile(root,linux/'lib/libisis.so',root/'etc/SpiceQL/spiceqldb.hdf')
    if read(host/'build.json')!=config:raise ValueError('Changed Linux controls')
    counts=collections.Counter()
    with zipfile.ZipFile(val/'class-linux.zip','w') as archive:
        for key,rec in sorted(inputs.items()):
            pristine=(src.parent/classes[key]['source']).read_bytes().decode('utf8','surrogateescape')
            adapted=portable(key,pristine).encode('utf8','surrogateescape')
            code=object_root/'src'/key/'unitTest.cpp'
            if adapted!=code.read_bytes() or filehash(code)!=rec['compiled_source']:raise ValueError('Different test source '+key)
            exe=object_root/'pe'/key/'unitTest.exe'
            binary=filehash(object_root/'host'/key/'unitTest')
            row=read(host/(key+'.class.json'))
            if row['app']!=key or row.get('key')!=signature([config,rec,binary,None]) or row['profile']!=signature(config):
                raise ValueError('Regenerate class test '+key)
            if row['details']['normalized']!=checksum(row['text']):raise ValueError('Inconsistent transcript '+key)
            data=json.dumps({k:row[k]for k in ('app','status','exit','seconds','text','binary','profile','key','details')},
                    allow_nan=False,ensure_ascii=False,sort_keys=True).encode('utf8')
            if any((p.as_posix()+'/').encode() in data for p in (Path.home(),w)):raise ValueError('Local path in '+key)
            archive.writestr(zipfile.ZipInfo(key+'.json',(2025,1,1,0,0,0)),data,compress_type=zipfile.ZIP_DEFLATED)
            shutil.copy2(exe,compiled/(key+'.exe'))
            counts[row['status']]+=1
            seconds=float(row['seconds'])
            plan['cases'].append(dict(id='OBJ-'+key,app=key,kind='object-test',
                abs_tol=rec['abs_tol'],linux_seconds=seconds,timeout=min(3600,max(180,math.ceil(seconds*20+90))),
                linux_exit=row['exit'],linux_sha256=checksum(row['text']),binary=filehash(exe)))
            if key=='ProcessMapMosaic':
                grid=row['details']['grid']
                independent=read(build/'grid-linux.json')['stock']
                if any(independent[k]!=v for k,v in grid.items()):raise ValueError('Check the cropped grid against stock')
                plan['cases'][-1]['linux_grid']=grid
    plan['classes']=dict(profile=config,linux=dict(counts),total=len(classes),
          registered=sum(1 for r in inputs.values() if r['registered']),adapted=sorted(k for k,r in inputs.items() if r['adapted']))
    print('Independent class tests',plan['classes']['total'],'Linux',dict(counts),flush=True)

def audit(root,plan):
    val=root/'validation'
    meta=plan['classes']
    info=read(val/'class-index.json')
    refs=info['cases']
    tests={c['app']:c for c in plan['cases'] if c['kind']=='object-test'}
    if len(tests)!=358 or set(tests)!=set(refs) or len(refs)!=meta['total']:raise ValueError('Missing class programs')
    if {p.stem for p in (val/'class-bin').glob('*.exe')}!=set(tests):raise ValueError('Extra class program')
    if info['fixtures']!=filehash(val/'class-fixtures.zip'):raise ValueError('Bad class data ZIP')
    profile=meta['profile']
    if any(v!=filehash(root/'tests'/k)for k,v in profile['scripts'].items()):raise ValueError('Stale class scripts')
    if profile['preferences']!=filehash(root/'TestPreferences') or profile['seed']!=filehash(root/'etc/SpiceQL/spiceqldb.hdf'):
        raise ValueError('Class environment mismatch')
    counts=collections.Counter()
    with zipfile.ZipFile(val/'class-fixtures.zip')as z,zipfile.ZipFile(val/'class-linux.zip') as archive:
        if z.testzip() or sorted(archive.namelist())!=sorted(k+'.json' for k in refs):raise ValueError('Class ZIP inventory')
        seen=set()
        for key,c in tests.items():
            row=json.loads(archive.read(key+'.json'))
            ref=refs[key]
            if (signature([profile,ref,row['binary'],None])!=row['key'] or row['app']!=key or
                checksum(row['text'])!=c['linux_sha256'] or row['exit']!=c['linux_exit'] or
                c['binary']!=filehash(val/'class-bin'/(key+'.exe'))):raise ValueError('Class data mismatch '+key)
            if c['abs_tol']!=ref['abs_tol']:raise ValueError('Class tolerances changed')
            if key=='ProcessMapMosaic' and row['details']['grid']!=c['linux_grid']:raise ValueError('Grid data changed')
            for name,r in ref['media'].items():
                if r!=info['inputs'][name]:raise ValueError('Missing class fixture '+key)
                seen.add(name)
            counts[row['status']]+=1
    if seen!=set(info['inputs']) or counts!=meta['linux']:raise ValueError('Class ledger mismatch')
    for name,f in info['inputs'].items():
        p=root/f['path']
        if f['bytes']!=p.stat().st_size or f['sha256']!=filehash(p):raise ValueError(name)
    return dict(total=len(tests),registered=meta['registered'],named_inputs=len(seen),linux=dict(counts))
