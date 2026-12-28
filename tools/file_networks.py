"""Decode the isolated Linux control networks and independently compare them
with generic ISIS archives via an unmodified cnetdiff. Keep the raw PVL on
the build host. The distributable files undergo separate normalization.
"""
import collections,concurrent.futures,sys,tempfile,shutil,argparse
from pathlib import Path
from layout import a,w,out,linux,build
sys.path.insert(0,str(a/'tests'))
from output_capture import check,read,save,signature,readplan
from package_identity import filehash
from file_network import compare_public,view

def materials(plan,base):
    profile,outputs,by_file=check(plan,base)
    programs=read(build/'replay/reference-profile.json')['programs']
    if any(filehash(linux/'bin'/k)!=programs[k] for k in ('cnetdiff','cnetbin2pvl')):
        raise ValueError('Linux readers changed')
    queued={}
    for key,row in outputs.items():
        for name,item in row['files'].items():
            if name.lower().endswith('.net'):
                queued[(key,name)]=(item,by_file.get((key,name)))
    if len(queued)!=59 or sum(bool(r)for f,r in queued.values())!=43:raise ValueError('Wrong network comparison count')
    profile=dict(source=filehash(Path(__file__)),reader=filehash(a/'tests/file_network.py'),capture=profile)
    return profile,queued

def published(item):
    source=build/'public-truth/cache'/item['etag']
    if filehash(source)!=item['sha256']:raise ValueError('Different public file')
    return source.read_bytes()

def token(profile,key,name,value):
    return signature([profile,key,name,value])

def run(kit,base,dest,jobs):
    from data import env
    plan,_=readplan(kit)
    profile,queue=materials(plan,base)
    dest.mkdir(exist_ok=True,parents=True)
    save(dest/'profile.json',profile)
    config=env()
    config.update(ISIS_SAMPLES=str(out/'samples'),PROJ_DATA=str(linux/'share/proj'),
                  GDAL_DATA=str(linux/'share/gdal'),OMP_NUM_THREADS='1',PYTHONNOUSERSITE='1')
    for k in ('DISPLAY','WAYLAND_DISPLAY','LD_PRELOAD','PYTHONPATH','ISIS_PIXEL_REFERENCES'):config.pop(k,None)
    def one(entry):
        key,name=entry
        value=queue[entry]
        item,ref=value
        stamp=token(profile,key,name,value)
        body=dest/(stamp+'.pvl')
        path=dest/(stamp+'.json')
        if path.is_file() and body.is_file():
            r=read(path)
            if r.get('token')==stamp and r.get('pvl')==filehash(body):return r
        log=dest/(stamp+'.log')
        with tempfile.TemporaryDirectory(dir=w/'scratch',prefix='net-',ignore_cleanup_errors=True)as td:
            folder=Path(td)
            config1=dict(config,HOME=td,SPICEQL_CACHE_DIR=td,PWD=td,TEMP=td,TMP=td,USER='ISIS-validation')
            shutil.copyfile(base/key/name,folder/'current.net')
            print('Read',key,name,flush=True)
            data=view(folder,'current.net',config1,log)
            body.write_bytes(data.encode('utf8'))
            r=dict(token=stamp,id=key,file=name,pvl=filehash(body))
            if ref:r['public']=compare_public(folder,'current.net',config1,log,published(ref))
            save(path,r)
        return r
    with concurrent.futures.ThreadPoolExecutor(max_workers=jobs)as group:
        values=list(group.map(one,queue))
    print(len(values),collections.Counter(r.get('public',{}).get('status','NO_ARCHIVE') for r in values),flush=True)

def checked(plan,base,dest):
    meta,queue=materials(plan,base)
    if read(dest/'profile.json')!=meta:raise ValueError('Stale Linux network validation')
    rows={}
    for (key,name),v in queue.items():
        code=token(meta,key,name,v)
        file=dest/(code+'.pvl')
        r=read(dest/(code+'.json'))
        if (r['id']!=key or r['file']!=name or r['token']!=code or r['pvl']!=filehash(file)
            or ('public'in r)!=bool(v[1]) or 'public'in r and r['public']['status'] not in ('DIFFERENT','IDENTICAL')):
            raise ValueError('Wrong network view '+key)
        rows[key,name]=(file,r)
    return meta,rows

if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('kit',type=Path)
    p.add_argument('base',type=Path)
    p.add_argument('dest',type=Path)
    p.add_argument('--jobs',type=int,default=2)
    args=p.parse_args()
    run(args.kit.resolve(),args.base.resolve(),args.dest.resolve(),args.jobs)
