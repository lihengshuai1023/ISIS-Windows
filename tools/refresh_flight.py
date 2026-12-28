"""Regenerate both HiRISE control series after selecting the current JPL MRO orbit."""
from layout import *
import concurrent.futures,hashlib,shutil,argparse
from reference import run
from stage import update
def digest(f):
    with f.open('rb')as file:return hashlib.file_digest(file,'sha256').hexdigest()
def main(jobs):
    db=out/'data/mro/kernels/spk/kernels.0002.db'
    orbit='mro_psp6_ssd_mro110c.bsp'
    if orbit not in db.read_text() or 'mro_psp6.bsp' in db.read_text():raise ValueError(db)
    keys=[db,db.parent/orbit,out/'data/mro/kernels/ck/kernels.0002.db',
          out/'etc/SpiceQL/spiceqldb.hdf']
    profile={p.relative_to(out).as_posix():digest(p) for p in keys}
    for path in (build/'reference-tools/dem/libdem.so',linux/'lib/libisis.so',linux/'bin/hijitter',linux/'bin/noproj'):
        profile[path.name]=digest(path)
    target=build/'flight'/hashlib.sha256(json.dumps(profile,sort_keys=True).encode()).hexdigest()
    update(target/'profile.json',json.dumps(profile,indent=1)+'\n')
    todo=[]
    for group in ('official','remaining','stability','dempairs'):
        for c in json.loads((build/(group+'_cases.json')).read_bytes()):
            if c['app']=='hijitter':todo.append((group,c))
    if len(todo)!=6:raise ValueError([c['id'] for group,c in todo])
    def work(pair):
        group,c=pair
        name=c['id']
        folder=target/name
        log=folder/(name+'.log')
        old=folder/(name+'.json')
        print('Recalculating',name,flush=True)
        force=not old.exists() or not log.exists() or json.loads(old.read_bytes()).get('status')!='PASS'
        r,=run([c],group,1,force,folder)
        if r['status']!='PASS' or r['case']!=c or orbit not in log.read_text(errors='replace'):
            raise ValueError('Inspect control run '+name)
        print('Verified',name,digest(old),flush=True)
        return r
    with concurrent.futures.ThreadPoolExecutor(jobs)as pool:
        results=list(pool.map(work,todo))
    for p in keys:
        if digest(p)!=profile[p.relative_to(out).as_posix()]:raise ValueError('Catalog changed while in use')
    for group,c in todo:
        name=c['id']
        for suffix in ('.log','.json'):
            dest=w/'results'/group/(name+suffix)
            before=target/'prior'/dest.name
            before.parent.mkdir(exist_ok=True)
            if dest.exists() and not before.exists():shutil.copyfile(dest,before)
            pending=dest.with_suffix('.writing')
            shutil.copyfile(target/name/dest.name,pending)
            os.replace(pending,dest)
    print('Recomputed HiRISE controls',len(results),flush=True)
if __name__=='__main__':
    parser=argparse.ArgumentParser()
    parser.add_argument('--jobs',type=int,default=3)
    main(parser.parse_args().jobs)
