"""Build the round 8 same-solver controls in a private copy of release 7."""
from pathlib import Path
import json,sys,secrets
from layout import a,repo,build
from science_stage import controls,dump,write
from inventory import inventory,readplan
from package_identity import filehash,runtime_digest
from terrain_review import SCENES
from import_audit import audit,Image

def read(path):
    return json.loads(path.read_bytes())

def prepare(kit,base,work):
    from osgeo import gdal
    import pixels
    gdal.UseExceptions()
    gdal.SetConfigOption('GDAL_PAM_ENABLED','NO')
    if kit==base or not kit.is_relative_to(repo/'dist') or kit.name!='ISIS-Full-Test' or any((kit/'results').iterdir()):
        raise ValueError('Separate local copy required')
    plan,digest=readplan(base)
    meta=read(base/'release.json')
    previous=meta['id']
    if meta['round']!=7 or meta['plan_sha256']!=digest or len(inventory(plan))!=2050:
        raise ValueError('Unexpected baseline')
    if filehash(work/'control/isis.dll')!=filehash(base/'bin/isis.dll'):
        raise ValueError('Control re-link differs from baseline')
    if Image(work/'isis.dll').exports()!=Image(base/'bin/isis.dll').exports():
        raise ValueError('Exports changed')
    write(kit/'bin/isis.dll',(work/'isis.dll').read_bytes())
    bind=controls(kit)
    old=plan['diagnosis']['science_checks']
    if bind!=dict(old,library=filehash(kit/'bin/isis.dll')):
        raise ValueError('Unexpected change in C++ controls')
    plan['diagnosis']['science_checks']=bind
    refs={}
    sources={}
    for key in SCENES[:3]:
        folder=work/'replay'/(key+'-default')
        row=read(folder.with_suffix('.json'))
        extended=read(work/'replay'/(key+'-extended.json'))
        expected=plan['terrain_controls']['workflows'][key]
        info=row['linux_control']
        if (info['plan']!=digest or row['observed']!=expected['observed'] or
            set(row['pixels'])!=set(expected['streams']) or
            info['libraries']!={'c148.so':filehash(work.parent/'round7/c148.so')} or
            info['log']!=filehash(folder.with_suffix('.log'))):
            raise ValueError(key)
        sources[key]=info
        refs[key]={}
        for name,item in row['pixels'].items():
            ref=pixels.freeze(folder/name,kit/'validation/round8/pixels')
            if not all(item[k]==v==extended['pixels'][name][k] for k,v in ref.items()):
                raise ValueError('Mode or reference mismatch '+key+name)
            refs[key][name]=ref
    count=sum(len(files) for files in refs.values())
    samples=sum(img['samples'] for files in refs.values() for img in files.values())
    if count!=19:raise ValueError(count)
    plan['terrain_controls'].update(linux_pixels=refs,linux_sources=sources)
    dump(kit/'tests/plan.json',plan)
    if inventory(plan)!=inventory(readplan(base)[0]):raise ValueError('Original tests changed')
    for stem in ('terrain_review.py','raster_recheck.py'):
        write(kit/'tests'/stem,(a/'tests'/stem).read_bytes())
    write(kit/'tests/review3-ids.txt',('\r\n'.join(refs)+'\r\n').encode('ascii'))
    launch=a/'launchers/round8'
    for name in ('Run-Review-3.cmd','Open-ISIS-Extended.cmd'):
        write(kit/name,(launch/name).read_bytes())
    write(kit.parent/'Run-Review-3.cmd',(launch/'Run-Review-3-root.cmd').read_bytes())
    text=(launch/'START-HERE.txt').read_text()
    for file in (kit.parent/'00-使用说明.txt',kit/'START-HERE.txt',kit/'README.txt'):
        value=text
        if file.name=='README.txt':
            old=(base/file.name).read_text(encoding='utf-8-sig')
            value+='\n'+old[old.index('\n完整测试\n--------'):]
        write(file,value.replace('\n','\r\n').encode('utf-8-sig'))
    if (kit/'validation/copy-id.txt').read_bytes()==(base/'validation/copy-id.txt').read_bytes():
        write(kit/'validation/copy-id.txt',('ISIS native Windows USB copy '+secrets.token_hex(24)+'\n').encode('ascii'))
    files=[f for folder in ('3rdParty','lib','bin','validation','tests') for f in (kit/folder).rglob('*')
            if f.suffix.lower() in ('.pyd','.exe','.dll') and f.is_file()]
    report=audit(kit,files)
    if report!=read(base/'validation/native-imports.json'):raise ValueError('PE import graph changed')
    value=runtime_digest(kit)
    meta.update(round=8,previous_release=previous,plan_sha256=readplan(kit)[1],
        runtime_sha256=value,id='isis-10.0.0-asp4-win64-'+value,
        raster_recheck=dict(images=count,samples=samples,cases=list(refs)))
    file=Path('validation/cassis-pixels/case.json')
    cassis=read(base/file)
    if cassis['release']!=previous or meta['cassis_extra_sha256']!=filehash(base/file):
        raise ValueError('Invalid previous CaSSIS control')
    cassis['release']=meta['id']
    for name,h in cassis['files'].items():
        new=filehash(kit/name)
        if h!=new and name!='bin/isis.dll':raise ValueError(name)
        cassis['files'][name]=new
    dump(kit/file,cassis)
    meta.update(cassis_extra_sha256=filehash(kit/file))
    dump(kit/'release.json',meta)
    print(meta['id'],meta['raster_recheck'],report['files'],flush=True)
if __name__=='__main__':prepare(*(Path(x).resolve() for x in sys.argv[1:]))
