"""Run a fresh HiRISE example and retain the otherwise transient registration files.

Run only in a fresh development folder. The target commands are unmodified.
All inputs come from the sealed kit. Never add diagnostic cases to a test batch.
"""
from pathlib import Path
import argparse,json,os,shutil,sys,time,threading,concurrent.futures,hashlib
WIN=os.name=='nt'

def filehash(p):
    with p.open('rb')as fp:return hashlib.file_digest(fp,'sha256').hexdigest()
def load(p):return json.loads(p.read_bytes())

def retain(cwd,dest,stop):
    # hijitter removes its FLATFILE and first-pass cubes before returning.
    # Only read the temporary images once the registration has started.
    files={}
    while not stop.wait(1.2):
        for base in (cwd,cwd/'tmp'):
            for name in ('first4-5.flat','first5-6.flat'):
                sample=base/name
                if not sample.is_file():continue
                try:
                    content=sample.read_bytes()
                    if content and files.get(name)!=len(content):
                        (dest/name).write_bytes(content)
                        files[name]=len(content)
                        print(dest.name,name,len(content),flush=True)
                    for img in base.glob('noproj.*.cub'):
                        if img.name in files:continue
                        with img.open('rb')as stream,(dest/img.name).open('wb')as copy:
                            shutil.copyfileobj(stream,copy,2**20)
                        files[img.name]=(dest/img.name).stat().st_size
                        print(dest.name,img.name,files[img.name],flush=True)
                except FileNotFoundError:continue
    return files

def trial(kit,root,mode,plan,recipe):
    from driver import process
    from inventory import signature
    dest=root/mode
    dest.mkdir(parents=True,exist_ok=False)
    cwd=dest/'run'
    cwd.mkdir()
    c=dict(recipe)
    secondary=c.pop('dem_pair')
    if mode in ('amended','amended-linear'):
        c.update(dem_oracle=True,pixels=secondary['pixels'],reference=secondary['reference'])
    release=load(kit/'release.json')
    env0={}
    if WIN:
        from run_suite import environment
        env0=environment(cwd,True)
        home=kit/'bin'
        library=home/'isis.dll'
        ext='.exe'
    else:
        from data import env
        from layout import build,linux
        env0=env()
        data=(kit/'data').as_posix()
        env0.update(ISISDATA=data,SPICEROOT=data,ALESPICEROOT=data,ISIS_SAMPLES=(kit/'samples').as_posix(),
                    ISIS_VALIDATION_FIXED_BIN=str(build/'reference-tools'),
                    ISIS_VALIDATION_DB=str(kit/'etc/SpiceQL/spiceqldb.hdf'),
                    PROJ_DATA=str(linux/'share/proj'),GDAL_DATA=str(linux/'share/gdal'),OMP_NUM_THREADS='1',
                    PYTHONNOUSERSITE='1')
        for k in ('DISPLAY','WAYLAND_DISPLAY','PYTHONPATH','ISIS_PIXEL_REFERENCES','LD_PRELOAD'):env0.pop(k,None)
        home=linux/'bin'
        library=linux/'lib/libisis.so'
        ext=''
    programs={name:filehash(home/(name+ext))for name in ('hijitter','noproj','appjit','hijitreg','spiceinit','ckwriter')}
    programs['library']=filehash(library)
    if c.get('dem_oracle'):programs['dem/libdem.so']=filehash(build/'reference-tools/dem/libdem.so')
    if c.get('stable_warp') and not WIN:
        programs['bilinear/libreferencewarp.so']=filehash(build/'reference-tools/bilinear/libreferencewarp.so')
    meta=dict(mode=mode,build=release['id'],plan=release['plan_sha256'],programs=programs,recipe=signature(recipe),
              source=filehash(Path(__file__)),driver=filehash(kit/'tests/driver.py'))
    (dest/'profile.json').write_text(json.dumps(meta,indent=1)+'\n',encoding='utf8')
    print(mode,c['id'],'started',flush=True)
    stop=threading.Event()
    with concurrent.futures.ThreadPoolExecutor(max_workers=1)as pool:
        watch=pool.submit(retain,cwd,dest,stop)
        try:
            result=process(c,cwd,env0,c['reference'],save=dest/'stdout.log',
                           linux_replay=None if WIN else kit/'validation/pixels')
        finally:stop.set()
        files=watch.result()
    (dest/'record.json').write_text(json.dumps(result,allow_nan=False)+'\n',encoding='utf8')
    print(mode,result['status'],result.get('reason',''),result['seconds'],sorted(files),flush=True)
    if result['status']=='FAIL' or not WIN and result['status']!='PASS':raise RuntimeError('Review '+mode)
    for fn in ('first4-5.flat','first5-6.flat'):
        if not (dest/fn).is_file():raise ValueError('Could not capture '+fn)

def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('kit',type=Path)
    p.add_argument('dest',type=Path)
    p.add_argument('variants',nargs='+')
    p.add_argument('--jobs',type=int,default=1)
    args=p.parse_args()
    kit=args.kit.resolve(strict=True)
    root=args.dest.resolve()
    if root.is_relative_to(kit):raise ValueError('Use an isolated diagnostic directory')
    sys.path.insert(0,str(kit/'tests'))
    if WIN:
        import ctypes
        ctypes.windll.kernel32.SetDllDirectoryW('')
        dll=os.add_dll_directory(str(kit/'bin'))
        from run_suite import environment
        root.mkdir(exist_ok=True,parents=True)
        os.environ.update(environment(root,True))
    file=kit/'tests/plan.json'
    plan=load(file)
    if filehash(file)!=load(kit/'release.json')['plan_sha256']:raise ValueError('Plan changed')
    lookup={c['id']:c for c in plan['cases']}
    valid=('wine','wine-linear') if WIN else ('stock','amended','stock-linear','amended-linear')
    if not set(args.variants)<=set(valid):raise ValueError(args.variants)
    with concurrent.futures.ThreadPoolExecutor(args.jobs)as pool:
        futures=[pool.submit(trial,kit,root,v,plan,lookup[('W-' if v.endswith('-linear')else '')+'T-hijitter-withCrop'])
                 for v in args.variants]
        for f in futures:f.result()

if __name__=='__main__':main()
