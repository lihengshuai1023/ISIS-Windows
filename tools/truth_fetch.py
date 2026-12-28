"""Collect the generic public truth files for covered application Makefiles.

Only read the public ISIS test collection, as data. Ignore obsolete directories
and machine-specific alternatives. Verify object ETags and an additional SHA-256.
"""
from layout import *
import argparse,hashlib,re,concurrent.futures,urllib.parse,threading,time
from catalog import endpoint,fetch_asset
from official import base,index

folder=build/'public-truth'
def read(f):return json.loads(f.read_bytes())

def items(kit):
    dirs=read(kit/'validation/upstream-coverage.json')['folders']
    wanted={}
    for k,v in sorted(index().items()):
        prefix,sep,name=k.partition('/truth/')
        if not sep or prefix not in dirs or not v['bytes']:continue
        if (not re.fullmatch(r'[A-Za-z0-9_. /+()@,-]+',k) or k.startswith('/')
            or any(piece in ('','.','..') for piece in k.split('/'))
            or Path(k).suffix.lower() not in ('.cub','.txt','.pvl','.net','.raw','.csv','.img','.imq')):
            raise ValueError('Review official test artifact '+k)
        if not re.fullmatch(r'[0-9a-f]{32}(?:-\d+)?',v['etag']):raise ValueError(v['etag'])
        wanted[k]=v
    if not wanted or sum(r['bytes']for r in wanted.values())>2400*2**20:raise ValueError('Review selection')
    return wanted

def collect(kit,jobs):
    target=items(kit)
    cache=folder/'cache'
    cache.mkdir(exist_ok=True,parents=True)
    buckets={}
    for key,row in target.items():
        buckets.setdefault((row['etag'],row['bytes']),[]).append(key)
    def acquire(group):
        (etag,length),keys=group
        path=cache/etag
        if path.exists() and (path.is_symlink() or not path.is_file()):raise ValueError('Unexpected cache path')
        start=time.monotonic()
        for key in keys:
            try:
                if not path.exists():
                    tmp=path.with_suffix('.part')
                    fetch_asset(endpoint+base+urllib.parse.quote(key),tmp,length)
                else:tmp=path
                if tmp.stat().st_size!=length:raise ValueError('Output length mismatch '+key)
                sha=hashlib.sha256()
                md=hashlib.md5()
                segments=[]
                with tmp.open('rb') as f:
                    while block:=f.read(8*2**20):
                        sha.update(block)
                        md.update(block)
                        segments.append(hashlib.md5(block).digest())
                observed=md.hexdigest() if '-' not in etag else hashlib.md5(b''.join(segments)).hexdigest()+'-'+str(len(segments))
                if observed!=etag:raise ValueError('ETag mismatch '+key)
                if tmp!=path:tmp.rename(path)
                return keys,dict(sha256=sha.hexdigest(),etag=etag,bytes=length)
            except OSError:
                if key==keys[-1]:raise
    todo=sorted(buckets.items(),key=lambda entry:('/hijitter/'not in entry[1][0],'/thmproc/'not in entry[1][0],entry[1][0]))
    print('Gathering',len(target),'generic public products across',len(todo),'unique objects',sum(n for k,n in buckets),'bytes',flush=True)
    ledger={}
    failed={}
    with concurrent.futures.ThreadPoolExecutor(jobs) as pool:
        pending={pool.submit(acquire,pair):pair[1][0]for pair in todo}
        for i,job in enumerate(concurrent.futures.as_completed(pending),1):
            try:
                keys,details=job.result()
                for k in keys:ledger[k]=details
            except Exception as exc:
                key=pending[job]
                failed[key]=str(exc)[:260]
                print('Incomplete',key,str(exc)[:160],flush=True)
            if i%50==0 or i==len(todo) or i==10:print(i,len(todo),len(ledger),'verified',len(failed),'errors',flush=True)
    if failed:raise RuntimeError('Missing official products '+str(list(failed)[:4]))
    if ledger.keys()!=target.keys():raise ValueError('Check download selection')
    record=dict(url=endpoint+base,files=dict(sorted(ledger.items())),objects=len(buckets))
    temp=folder/'inventory.writing'
    temp.write_text(json.dumps(record,indent=1)+'\n',encoding='utf8')
    temp.replace(folder/'inventory.json')

if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('kit',type=Path)
    p.add_argument('--jobs',type=int,default=3)
    args=p.parse_args()
    collect(args.kit.resolve(strict=True),args.jobs)
