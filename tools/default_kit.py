"""Make a separate Windows release with the same 2050 primary cases and historical expectations."""
from pathlib import Path
import sys,secrets
from raster_kit import read,write,dump,readplan,inventory,controls,runtime_digest,filehash,repo,a,audit,Image

def prepare(kit,base,work):
    if kit==base or not kit.is_relative_to(repo/'dist') or kit.name!='ISIS-Full-Test' or any((kit/'results').iterdir()):
        raise ValueError('Separate local copy required')
    plan,digest=readplan(base)
    meta=read(base/'release.json')
    prior=meta['id']
    if meta['round']!=8 or len(inventory(plan))!=2050 or digest!=meta['plan_sha256']:
        raise ValueError('Wrong base release')
    if filehash(base/'bin/isis.dll')!=filehash(work/'control/isis.dll'):
        raise ValueError('Cannot reproduce the previous library')
    if Image(work/'isis.dll').exports()!=Image(base/'bin/isis.dll').exports():
        raise ValueError('Export table changed')
    write(kit/'bin/isis.dll',(work/'isis.dll').read_bytes())
    bind=controls(kit)
    if bind!=dict(plan['diagnosis']['science_checks'],library=filehash(kit/'bin/isis.dll')):
        raise ValueError('C++ controls changed')
    plan['diagnosis']['science_checks']=bind
    plan['terrain_controls']['warp_default']='extended'
    paired=[c['id'] for c in plan['cases'] if c.get('stable_warp') and c.get('paired_with')]
    if len(paired)!=12 or not all(k.startswith('W-') for k in paired):raise ValueError('Double controls changed')
    if inventory(plan)!=inventory(readplan(base)[0]):raise ValueError('Original cases changed')
    dump(kit/'tests/plan.json',plan)
    for stem in ('driver.py','run_suite.py','run_report.py','default_warp.py'):
        write(kit/'tests'/stem,(a/'tests'/stem).read_bytes())
    launch=a/'launchers/round9'
    def batch(out,src):
        write(out,src.read_text().replace('\n','\r\n').encode('ascii'))
    batch(kit/'Run-All.cmd',a/'launchers/Run-All.cmd')
    batch(kit.parent/'Run-All.cmd',launch/'Run-All-root.cmd')
    batch(kit/'Open-ISIS-Legacy.cmd',launch/'Open-ISIS-Legacy.cmd')
    write(kit/'Run-Review-3.cmd',(base/'Run-Review-3.cmd').read_bytes().replace(b'Round 8',b'Round 9').replace(b'default and extended',b'legacy and extended (default)'))
    write(kit/'validation/cassis-pixels/cassis_pixels.py',(launch/'cassis_pixels.py').read_bytes())
    if (kit/'validation/copy-id.txt').read_bytes()==(base/'validation/copy-id.txt').read_bytes():
        write(kit/'validation/copy-id.txt',('ISIS native Windows USB copy '+secrets.token_hex(24)+'\n').encode('ascii'))
    files=[f for folder in ('3rdParty','lib','bin','validation','tests') for f in (kit/folder).rglob('*')
            if f.suffix.lower() in ('.pyd','.exe','.dll') and f.is_file()]
    report=audit(kit,files)
    if report!=read(base/'validation/native-imports.json'):raise ValueError('Import graph changed')
    value=runtime_digest(kit)
    meta.update(round=9,previous_release=prior,plan_sha256=readplan(kit)[1],warp_default='extended',
                warp_double_controls=paired,runtime_sha256=value,id='isis-10.0.0-asp4-win64-'+value)
    file=Path('validation/cassis-pixels/case.json')
    cassis=read(base/file)
    if cassis['release']!=prior or meta['cassis_extra_sha256']!=filehash(base/file):raise ValueError('Wrong CaSSIS data')
    cassis['release']=meta['id']
    for name,h in cassis['files'].items():
        new=filehash(kit/name)
        if h!=new and name not in ('bin/isis.dll','tests/run_suite.py','tests/driver.py','validation/cassis-pixels/cassis_pixels.py'):
            raise ValueError(name)
        cassis['files'][name]=new
    cassis['files']['tests/default_warp.py']=filehash(kit/'tests/default_warp.py')
    dump(kit/file,cassis)
    meta['cassis_extra_sha256']=filehash(kit/file)
    dump(kit/'release.json',meta)
    print(meta['id'],meta['plan_sha256'],len(inventory(plan)),report['files'],flush=True)
if __name__=='__main__':prepare(*(Path(x).resolve() for x in sys.argv[1:]))
