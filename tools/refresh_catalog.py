"""Compare the MRO catalog with the actual NAIF attitude segment boundaries."""
from layout import build,out,w,linux
from reference import run
from catalog_check import parse,verify
from package_identity import filehash
import os,shutil,json,argparse,tempfile,subprocess

KEY='S-mro-catalog'
def get(p):return json.loads(p.read_bytes())
def main(apply):
    from data import env
    import spiceypy as sp
    dest=build/'catalog-check'
    base=w/'results/processing'
    previous=dest/'previous'
    for folder,source in ((previous,base),(dest/'detection',build/'replay')):
        folder.mkdir(exist_ok=True,parents=True)
        for suffix in ('.json','.log'):
            p=folder/(KEY+suffix)
            if not p.exists():shutil.copy2(source/p.name,p)
    old=get(previous/(KEY+'.json'))
    detection=get(dest/'detection'/(KEY+'.json'))
    if detection['id']!=KEY or detection['status']!='REVIEW':raise ValueError('Initial detection missing')
    root=out/'data'
    catalog=root/'mro/kernels/ck/kernels.0001.db'
    before=parse(catalog,root)
    with tempfile.TemporaryDirectory(dir=dest)as temp:
        tool,*args=old['case']['steps'][0]
        if tool!='kerneldbgen':raise ValueError(tool)
        subprocess.run([linux/'bin'/tool,*[v.replace('@data@',str(root)) for v in args]],
                       check=True,cwd=temp,env=env(),timeout=120)
        from pathlib import Path
        current=verify(Path(temp)/'index.db',root)
    if (len(before['coverage'])!=3 or before['dependencies']!=current['dependencies'] or
        not all(current['coverage'].get(k)==v for k,v in before['coverage'].items())):
        raise ValueError('The first catalog does not explain the older selections')
    # Read each CK directly, independently of the ISIS PVL writer.
    try:
        for k in ('LeapsecondKernel','SpacecraftClockKernel'):
            sp.furnsh(str(root/current['dependencies'][k]))
        for key,interval in current['coverage'].items():
            path=str(root/key)
            if list(sp.ckobj(path))!=[-74000]:raise ValueError('Different NAIF object in '+key)
            window=sp.ckcov(path,-74000,False,'SEGMENT',0.,'TDB')
            bounds=[sp.timout(t,'YYYY MON DD HR:MN:SC.###### TDB ::TDB') for t in window]
            if bounds!=interval:raise ValueError((key,bounds,interval))
    finally:
        sp.kclear()
    refreshed=dest/'refreshed'
    new,=run([old['case']],'processing',threads=1,force=True,output_directory=refreshed)
    for info,count in ((old,3),(new,6)):
        if info['status']!='PASS':raise ValueError(info['status'])
        content=info['reference']['files']['index.db']['content']
        if (content['blocks']!=dict(Dependencies=1,Selection=count,SpacecraftPointing=1)
            or content['keys']!=dict(File=count,Group=count+1,LeapsecondKernel=1,Object=1,RunTime=1,
                  SpacecraftClockKernel=1,Time=count,Type=count)):
            raise ValueError('Invalid pointing table')
    result=dict(id=KEY,previous=before,current=current,object_id=-74000,
                application_sha256=filehash(linux/'bin/kerneldbgen'),independent=sp.tkvrsn('TOOLKIT'),
                scope='All six segment windows were read directly by ckcov, in TDB, with the packaged clocks.')
    (dest/'control.json').write_text(json.dumps(result,indent=1)+'\n')
    print('MRO segment windows 3 -> 6, all 12 endpoints exact to the displayed microsecond',flush=True)
    if apply:
        for suffix in ('.log','.json'):
            f=base/(KEY+suffix)
            tmp=f.with_suffix('.refresh')
            shutil.copy2(refreshed/f.name,tmp)
            os.replace(tmp,f)
if __name__=='__main__':
    p=argparse.ArgumentParser()
    p.add_argument('--apply',action='store_true')
    main(p.parse_args().apply)
