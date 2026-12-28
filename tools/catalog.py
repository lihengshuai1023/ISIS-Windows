"""Fetch public mission metadata and published calibration / test data from the ISIS archive.
This is a build-time download tool. End users get the upstream downloadIsisData script.
"""
from layout import *
import time,hashlib,concurrent.futures,subprocess,sys,urllib.parse,xml.etree.ElementTree as et
endpoint='https://asc-isisdata.s3.us-west-2.amazonaws.com/'
cache=w/'net/s3'
cache.mkdir(exist_ok=True)
def fetch(url,dest,timeout=200):
    dest.parent.mkdir(parents=True,exist_ok=True)
    subprocess.run(['curl','-fsSL','--retry','2','--max-time',str(timeout),'--connect-timeout','18','--proto','=https',url,'-o',dest],check=True)
def listing(prefix,delimiter=True,base='usgs_data/'):
    result={}
    continuation=''
    for n in range(80):
        args={'list-type':2,'prefix':base+prefix}
        if delimiter:args['delimiter']='/'
        if continuation:args['continuation-token']=continuation
        target=cache/(('' if base=='usgs_data/' else 'tests_')+prefix.replace('/','_')+('.dir' if delimiter else '.list')+str(n)+'.xml')
        if not target.exists() or not target.stat().st_size:fetch(endpoint+'?'+urllib.parse.urlencode(args),target)
        root=et.parse(target)
        for val in root.findall('{*}Contents'):
            key=val.findtext('{*}Key').removeprefix(base)
            result[key]={'bytes':int(val.findtext('{*}Size')),'etag':val.findtext('{*}ETag').strip('"')}
        for val in root.findall('{*}CommonPrefixes'):
            key=val.findtext('{*}Prefix').removeprefix(base)
            result[key]={'bytes':0,'etag':''}
        if root.findtext('{*}IsTruncated')!='true':break
        continuation=root.findtext('{*}NextContinuationToken')
    else: raise ValueError('Narrow the requested prefix: '+prefix)
    return result
def summary(prefix):
    items=listing(prefix)
    size=sum(v['bytes'] for v in items.values())
    print(prefix,len(items),size//1024,'KiB',' '.join(p.removeprefix(prefix) for p in sorted(items)[:14]),flush=True)
    return items
def fetch_asset(url,path,size):
    # For multi-GB DEMs keep validated transport progress across network resets.
    for attempt in range(7):
        if path.exists() and path.stat().st_size==size:return
        offset=path.stat().st_size if path.exists() else 0
        if offset>size:raise ValueError(path)
        path.parent.mkdir(parents=True,exist_ok=True)
        resp=subprocess.run(['curl','--proto','=https','-fsSL','--connect-timeout','18','--max-time','1200',
                    *(['--continue-at','-'] if offset else []),url,'-o',path])
        if not resp.returncode and path.stat().st_size==size:return
        if resp.returncode==33:fetch(url,path,1200)
        time.sleep(min(9,1+attempt*2))
    raise OSError('Incomplete asset '+str(path))
def download(item,base='usgs_data/'):
    key,stats=item
    if not key or key.startswith('/') or '..' in key.split('/'):raise ValueError(key)
    p=w/('assets' if base=='usgs_data/' else 'official')/key
    if p.is_file() and p.stat().st_size==stats['bytes']:pass
    else:fetch_asset(endpoint+base+urllib.parse.quote(key),p,stats['bytes'])
    if p.stat().st_size!=stats['bytes']:raise IOError(f'Size mismatch {key}')
    if len(stats['etag'])==32:
        with p.open('rb') as data:
            if hashlib.file_digest(data,'md5').hexdigest()!=stats['etag']:raise IOError(f'ETag mismatch {key}')
    if '-' in stats['etag']:
        value,count=stats['etag'].rsplit('-',1)
        for block in (8,16,5,10,32,64,100,128):
            size=block*2**20
            if int(count)!=(stats['bytes']+size-1)//size:continue
            digest=hashlib.md5()
            with p.open('rb') as data:
                while part:=data.read(size):digest.update(hashlib.md5(part).digest())
            if digest.hexdigest()==value:break
        else:print('Check multipart ETag manually',key,stats['etag'],flush=True)
    with p.open('rb') as data:sha=hashlib.file_digest(data,'sha256').hexdigest()
    print('OK',key,stats['bytes'],sha,flush=True)
    return sha
def get(items,threads=5):
    with concurrent.futures.ThreadPoolExecutor(threads) as pool:
        return dict(zip(items,pool.map(download,items.items())))
if __name__=='__main__':
    args=sys.argv[2:]
    if sys.argv[1]=='ls':
        with concurrent.futures.ThreadPoolExecutor(5) as pool: list(pool.map(summary,args))
    elif sys.argv[1]=='get':
        jobs={}
        for key in args: jobs[key]=listing(key)[key]
        get(jobs)
    elif sys.argv[1]=='match':
        import re
        jobs={}
        for key in args:
            prefix,regex=key.split(':',1)
            jobs.update({k:v for k,v in listing(prefix).items() if re.fullmatch(regex,k[len(prefix):])})
        print(len(jobs),sum(x['bytes'] for x in jobs.values()),flush=True)
        if sum(x['bytes'] for x in jobs.values())>512*1024**2:raise ValueError('Narrow this list')
        get(jobs)
