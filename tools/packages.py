#!/usr/bin/env python3
"""Resolve and verify an isolated UCRT64 dependency tree. No system install."""
import concurrent.futures,hashlib,json,os,re,sys,subprocess,tarfile
from pathlib import Path

prefix='mingw-w64-ucrt-x86_64-'
url='https://repo.msys2.org/mingw/ucrt64/'
def db(path):
    out={}
    with tarfile.open(path) as f:
        for p in f:
            if not p.name.endswith('/desc'):continue
            data=f.extractfile(p).read().decode()
            fields={b.splitlines()[0].strip('%'):b.splitlines()[1:] for b in data.strip().split('\n\n') if b}
            name=fields["NAME"][0].removeprefix(prefix)
            def key(x):
                return fields.get(x,[''])[0]
            def base(rec):return re.split('[=<>]',rec)[0].removeprefix(prefix)
            out[name]=dict(filename=key('FILENAME'),sha256=key('SHA256SUM'),bytes=int(key('CSIZE')),dependencies=[base(x) for x in fields.get('DEPENDS',[])],provides=[base(x) for x in fields.get('PROVIDES',[])])
    return out

def collect(names,recursive=True):
    result={}
    pd=db(Path('net/ucrt64.db'))
    provides={n:k for k,v in pd.items() for n in v['provides']}
    def add(k):
        if k not in pd:k=provides.get(k,k)
        if k in result:return
        if k not in pd:
            print('Missing',k,file=sys.stderr)
            return
        result[k]=pd[k]
        if recursive:
            for name in result[k]['dependencies']:add(name)
    for name in names:add(name)
    return result

def fetch(job):
    k,meta=job
    name=meta['filename']
    assert re.fullmatch(r'[-+_.~a-zA-Z0-9]+\.pkg\.tar\.zst',name),name
    dest=Path('net')/name
    def verified():
        if not dest.exists() or dest.stat().st_size!=meta['bytes']:return False
        with dest.open('rb') as f:return hashlib.file_digest(f,'sha256').hexdigest()==meta['sha256']
    if not verified():
        rc=subprocess.run(['curl','-fsSL','--retry','2','--max-time','360','--connect-timeout','18','--proto','=https',url+name,'-o',str(dest)])
        if rc.returncode or not verified():
            print('FAILED',k,flush=True)
            return False
    print('Verified',k,meta['bytes'],flush=True)
    return True

def unpack(job):
    k,meta=job
    dest=Path('net')/meta['filename']
    target=Path('deps')
    flag=target/(meta['filename']+'.done')
    if flag.exists():return True
    if not dest.exists():return False
    with dest.open('rb') as f:
        if hashlib.file_digest(f,'sha256').hexdigest()!=meta['sha256']:return False
    with tarfile.open(dest,'r|*') as f:
        def select(members):
            for m in members:
                if not m.name.startswith('ucrt64/'):continue
                if m.name.startswith(('ucrt64/share/doc/', 'ucrt64/share/man/', 'ucrt64/share/locale/')):continue
                yield m
        f.extractall(target,members=select(f),filter='data')
    flag.write_text(meta['sha256'])
    print("Extracted",k,flush=True)
    return True

if __name__=='__main__':
    mode=sys.argv[1]
    names=sys.argv[2:]
    if mode=='info':
        data=db(Path('net/ucrt64.db'))
        for name in names:
            for k in data:
                if re.fullmatch(name,k):
                    print(k, data[k]['bytes']//1024, ' '.join(data[k]['dependencies']))
        sys.exit()
    jobs=collect(names,mode.endswith('+'))
    if mode.startswith('ls'):
        print(len(jobs),sum(v['bytes'] for v in jobs.values())//1024**2, 'MiB')
        print(' '.join(jobs))
    elif mode.startswith('get'):
        with concurrent.futures.ThreadPoolExecutor(6) as pool:
            results=list(pool.map(fetch,jobs.items()))
        if not all(results):sys.exit(1)
    elif mode.startswith('unpack'):
        results=[unpack(j) for j in jobs.items()]
        if not all(results):sys.exit(1)
    elif mode.startswith('lock'):
        print(json.dumps(jobs,sort_keys=True,indent=2))
    else: raise ValueError(mode)
