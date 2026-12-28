"""Resume a large multipart S3 product and verify its published multipart ETag."""
from catalog import *
from supplement import index
import http.client,time,os,threading,shutil
def assemble(key,threads=2):
    entry=json.loads((build/'supplemental.json').read_bytes())[key]
    size,etag=entry['bytes'],entry['etag']
    chunk=8*1024*1024
    count=(size+chunk-1)//chunk
    assert etag.endswith('-'+str(count))
    pool=threading.local()
    path='/usgs_data/'+urllib.parse.quote(key)
    base=w/'net/segments'/etag
    base.mkdir(parents=True,exist_ok=True)
    def transfer(i):
        start=i*chunk
        stop=min(start+chunk,size)-1
        p=base/f'{i:04d}.part'
        n=stop-start+1
        if p.exists() and p.stat().st_size==n:return
        for attempt in range(12):
            try:
                # A parallel full-file attempt, if any, can already have this block.
                local=w/'assets'/key
                if local.exists() and local.stat().st_size>stop:
                    with local.open('rb') as f:f.seek(start);data=f.read(n)
                else:
                    if not hasattr(pool,'session'):
                        pool.session=http.client.HTTPSConnection(urllib.parse.urlparse(endpoint).hostname,timeout=75)
                    session=pool.session
                    session.request('GET',path,headers={'Range':f'bytes={start}-{stop}','If-Match':'"'+etag+'"'})
                    r=session.getresponse()
                    if r.status!=206 or r.getheader('Content-Range')!=f'bytes {start}-{stop}/{size}':raise ValueError((i,r.status,r.getheader('Content-Range')))
                    data=r.read(n+1)
                if len(data)!=n:raise ValueError((i,len(data),n))
                p.write_bytes(data)
                print('Received',i,len(data),flush=True)
                return
            except Exception as e:
                print('Retry',i,type(e).__name__,str(e)[:80],flush=True)
                if hasattr(pool,'session'):pool.session.close();del pool.session
                time.sleep(min(25,2**attempt))
        raise IOError(i)
    with concurrent.futures.ThreadPoolExecutor(threads) as task:list(task.map(transfer,reversed(range(count))))
    temp=base/'product.cub'
    multi,sha=hashlib.md5(),hashlib.sha256()
    with temp.open('wb') as f:
        for i in range(count):
            block=(base/f'{i:04d}.part').read_bytes()
            f.write(block)
            multi.update(hashlib.md5(block).digest())
            sha.update(block)
    assert temp.stat().st_size==size and multi.hexdigest()+'-'+str(count)==etag
    dst=out/'data'/key
    dst.parent.mkdir(parents=True,exist_ok=True)
    if not dst.exists():os.replace(temp,dst)
    print('Verified',key,etag,sha.hexdigest(),flush=True)
    index()
if __name__=='__main__':
    for version in sys.argv[1:] or ['0005']:
        assert version in ('0004','0005')
        assemble('base/dems/molaMarsPlanetaryRadius'+version+'.cub')
