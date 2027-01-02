"""Install release 11 on an isolated local copy of release 10."""
from pathlib import Path
import sys,secrets
from raster_kit import read,write,dump,readplan,inventory,controls,runtime_digest,filehash,repo,a,audit,Image
import moc_default_kit,object_baselines,current_baseline
from science_review import require

def prepare(kit,base,work):
    require(kit!=base and kit.is_relative_to(repo/'dist') and kit.name=='ISIS-Full-Test' and
            not any((kit/'results').iterdir()),'Separate local copy required')
    plan,digest=readplan(base)
    meta=read(base/'release.json')
    prior=meta['id']
    require(meta['round']==10 and len(inventory(plan))==2050 and digest==meta['plan_sha256'] and
            meta['warp_default']=='extended','Unexpected base')
    engine=work/'engine'
    proof=read(engine/'audit.json')
    require(filehash(base/'bin/isis.dll')==filehash(engine/'control/isis.dll')==proof['previous']
            and filehash(engine/'isis.dll')==proof['dll'] and
            Image(engine/'isis.dll').exports()==Image(base/'bin/isis.dll').exports(),'Unexpected DLL')
    for name,h in proof['files'].items():require(filehash(a/name)==h,'Different source '+name)
    write(kit/'bin/isis.dll',(engine/'isis.dll').read_bytes())
    trial=kit/'validation/patch-edge'
    if trial.exists():
        require(filehash(trial/'control.json')==meta['edge_sha256'],'Unexpected supplemental files')
        trial.rename(kit.parent/'Local-verification'/'round10-isolated')
    del meta['edge_sha256']
    bind=controls(kit)
    require(bind==dict(plan['diagnosis']['science_checks'],library=proof['dll']),'C++ binding changed')
    plan['diagnosis']['science_checks']=bind
    moc_default_kit.apply(kit,plan,work/'mocrefs')
    plan['workflow_baselines']=current_baseline.references(plan)
    plan['object_baselines']=object_baselines.references(plan)
    ids=[*plan['workflow_baselines'],*plan['object_baselines'],*plan['moc_default']]
    require(len(set(ids))==len(ids)==31 and set(ids)==set(plan['warp_review']['ids'])|
            {'T-cam2map-mpp','T-cam2map-rngmap'},'Baseline set changed')
    plan['baseline_ids']=ids
    require(inventory(plan)==inventory(readplan(base)[0]),'Inventory or historical references changed')
    dump(kit/'tests/plan.json',plan)
    for stem in ('current_baseline','moc_default','object_baselines','run_suite','run_report','resume'):
        write(kit/'tests'/(stem+'.py'),(a/'tests'/(stem+'.py')).read_bytes())
    for f in (a/'tests').glob('*.py'):
        require(filehash(f)==filehash(kit/'tests'/f.name),'Test source mismatch '+f.name)
    launch=a/'launchers/round11'
    def batch(out,src):
        write(out,src.read_text().replace('\n','\r\n').encode('ascii'))
    batch(kit/'Run-All.cmd',a/'launchers/Run-All.cmd')
    batch(kit.parent/'Run-All.cmd',a/'launchers/round9/Run-All-root.cmd')
    batch(kit/'Run-Review-29.cmd',launch/'Run-Review-29.cmd')
    batch(kit.parent/'Run-Review-29.cmd',launch/'Run-Review-29-root.cmd')
    if (kit/'validation/copy-id.txt').read_bytes()==(base/'validation/copy-id.txt').read_bytes():
        write(kit/'validation/copy-id.txt',('ISIS native Windows USB copy '+secrets.token_hex(24)+'\n').encode('ascii'))
    files=[f for folder in ('3rdParty','lib','bin','validation','tests') for f in (kit/folder).rglob('*')
           if f.suffix.lower() in ('.pyd','.exe','.dll') and f.is_file()]
    require(audit(kit,files)==read(base/'validation/native-imports.json'),'Import graph changed')
    value=runtime_digest(kit)
    meta.update(round=11,previous_release=prior,plan_sha256=readplan(kit)[1],
                moc_edge_default=True,baseline_count=len(ids),moc_points={k:len(v['restored']) for k,v in plan['moc_default'].items()},
                runtime_sha256=value,id='isis-10.0.0-asp4-win64-'+value)
    file=Path('validation/cassis-pixels/case.json')
    cassis=read(base/file)
    require(cassis['release']==prior and meta['cassis_extra_sha256']==filehash(base/file),'Bad CaSSIS release')
    cassis['release']=meta['id']
    for name,h in cassis['files'].items():
        new=filehash(kit/name)
        if h!=new and name not in ('bin/isis.dll','tests/run_suite.py'):raise ValueError(name)
        cassis['files'][name]=new
    dump(kit/file,cassis)
    meta['cassis_extra_sha256']=filehash(kit/file)
    dump(kit/'release.json',meta)
    print(meta['id'],meta['plan_sha256'],meta['moc_points'],flush=True)
if __name__=='__main__':prepare(*(Path(x).resolve() for x in sys.argv[1:]))
