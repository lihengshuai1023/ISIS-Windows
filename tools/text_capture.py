"""Repeat the Linux workflows for public text and auxiliary-file diagnostics.
Save only the products needed by later readers. Work on fresh local copies.
"""
from layout import a,linux,build,out,w
import argparse,collections,concurrent.futures,re,sys,tempfile,shutil,traceback
from pathlib import Path
sys.path.insert(0,str(a/'tests'))
from inventory import signature,readplan
from driver import process,below
from text_routes import prepare,read
from package_identity import filehash
from replay import save

def environment():
    from data import env
    base=env()
    base.update(ISIS_VALIDATION_FIXED_BIN=str(build/'reference-tools'),
        ISIS_VALIDATION_DB=str(out/'etc/SpiceQL/spiceqldb.hdf'),ISIS_SAMPLES=str(out/'samples'),
        PROJ_DATA=str(linux/'share/proj'),GDAL_DATA=str(linux/'share/gdal'),
        OMP_NUM_THREADS='1',PYTHONNOUSERSITE='1',HOME=str(w/'linhome'))
    for k in ('DISPLAY','WAYLAND_DISPLAY','LD_PRELOAD','PYTHONPATH','ISIS_PIXEL_REFERENCES'):base.pop(k,None)
    return base

def inputs(case,specs):
    data=set()
    for spec in specs.values():
        if 'path'in spec:
            if spec['path'] not in case['reference']['files']:raise ValueError('Unlisted file')
            data.add(spec['path'])
        if spec['action']=='merge':data.update(('output/outsplit01.net','output/outsplit02.net'))
        if spec['action']=='reimport':data.add('input/3133_h1.cub')
    return sorted(data)

def config(plan):
    routes=prepare(plan)
    current=read(build/'replay/reference-profile.json')
    for name,code in current['comparison'].items():
        path=a/'tests'/name
        if not path.is_file():path=a/'tools'/name
        if filehash(path)!=code:raise ValueError('Changed reference '+name)
    cases={c['id']:{k:v for k,v in c.items()if k!='dem_pair'}for c in plan['cases']if c['id']in routes}
    if len(cases)!=279 or sum(map(len,routes.values()))!=463:raise ValueError('Recheck supplemental inventory')
    profile=dict(source=filehash(Path(__file__)),reference=signature(current),
        amended=filehash(build/'reference-tools/phoemplocal'))
    return profile,cases,routes

def verified(base,profile,case,wanted):
    row=read(base/'record.json')
    if (row['id']!=case['id']or row['token']!=signature([profile,case,wanted])or row['status']!='PASS'
        or sorted(row['files'])!=wanted or row['log']!=filehash(base/'capture.log')
        or any(filehash(below(base,name))!=sha for name,sha in row['files'].items())):
        raise ValueError('Invalid file capture '+case['id'])
    return row

def run(kit,dest,jobs):
    plan,_=readplan(kit)
    profile,cases,routes=config(plan)
    base=environment()
    dest.mkdir(exist_ok=True,parents=True)
    save(dest/'profile.json',profile)
    def one(key):
        case=cases[key]
        if not re.fullmatch(r'[A-Za-z0-9_-]+',key):raise ValueError(key)
        folder=dest/key
        folder.mkdir(exist_ok=True)
        data=folder/'record.json'
        wanted=inputs(case,routes[key])
        if data.exists():
            try:return verified(folder,profile,case,wanted)
            except (ValueError,FileNotFoundError):pass
        report=dict(id=key,status='FAIL',files={},token=signature([profile,case,wanted]))
        log=folder/'capture.log'
        try:
            with tempfile.TemporaryDirectory(dir=w/'scratch',prefix='vt-',ignore_cleanup_errors=True)as td:
                temp=Path(td)
                r=process(case,temp,base,case['reference'],save=log,linux_replay=kit/'validation/pixels')
                if r['status']!='PASS':raise ValueError(r.get('reason','Baseline differs'))
                for name in wanted:
                    f=below(temp,name)
                    path=below(folder,name)
                    if f.is_symlink()or not f.is_file():raise ValueError('Missing '+name)
                    path.parent.mkdir(exist_ok=True,parents=True)
                    shutil.copyfile(f,path)
                    report['files'][name]=filehash(f)
                report.update(status='PASS',log=filehash(log),seconds=r['seconds'])
        except Exception as exc:
            with log.open('a') as f:f.write(traceback.format_exc())
            report['reason']=repr(exc)[:365]
        save(data,report)
        return report
    pending=sorted(cases,key=lambda k:-cases[k]['linux_seconds'])
    counts=collections.Counter()
    print(profile,'Workflows',len(pending),flush=True)
    with concurrent.futures.ThreadPoolExecutor(max_workers=jobs)as pool:
        queue=[pool.submit(one,k)for k in pending]
        for i,f in enumerate(concurrent.futures.as_completed(queue),1):
            r=f.result()
            counts[r['status']]+=1
            if i<=5 or i%10==0 or i==len(queue)or r['status']!='PASS':
                print(i,len(queue),r['id'],dict(counts),r.get('reason',''),flush=True)
    return int(counts['PASS']!=len(queue))

if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('kit',type=Path)
    p.add_argument('dest',type=Path)
    p.add_argument('--jobs',type=int,default=3)
    args=p.parse_args()
    sys.exit(run(args.kit.resolve(),args.dest.resolve(),args.jobs))
