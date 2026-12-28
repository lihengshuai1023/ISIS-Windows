"""Verify and expand the frozen source archives and Windows SDK without a system install."""
from layout import *
import sys,hashlib,tarfile,shutil,argparse,concurrent.futures,subprocess
import packages,sources
commit='4f24a9ac5e51c736ba8822f9e3402ea26c721405'
isis_sha='6bcda7854cfc0567fbdfa207577e134b5848739e9d7ac4c6d1c29f3786300dc2'
def sha(path):
    with path.open('rb') as f:return hashlib.file_digest(f,'sha256').hexdigest()
def run(archives,fetch=False):
    if not __debug__ or sys.version_info<(3,14):
        raise RuntimeError('Use host Python >= 3.14 with zstd support and assertions enabled')
    os.chdir(w)
    dep.mkdir(exist_ok=True)
    cache=w/'net'
    cache.mkdir(exist_ok=True)
    lock=json.loads((a/'packages.lock.json').read_bytes())
    def verify(job):
        name,url,ref,size=job
        dest=cache/name
        if not dest.exists():
            source=archives/name
            if source.exists():shutil.copyfile(source,dest)
            elif fetch:
                subprocess.run(['curl','--proto','=https','-fsSL','--retry','3','--max-time','720',
                                '--connect-timeout','25',url,'-o',str(dest)],check=True)
            else:raise FileNotFoundError(source)
        if size and dest.stat().st_size!=size:raise ValueError('Archive size mismatch: '+name)
        if sha(dest)!=ref:raise ValueError('Archive checksum mismatch: '+name)
    files=[(k,packages.url+k,v['sha256'],v['bytes']) for k,v in lock.items()]
    for name,(project,rev,reference) in sources.sources.items():
        files.append((f'{name}-{rev}.tar.gz',f'https://codeload.github.com/{project}/tar.gz/{rev}',reference,0))
    with concurrent.futures.ThreadPoolExecutor(3) as pool:list(pool.map(verify,files))
    print('Verified',len(files),'archives',flush=True)
    for n,v in lock.items():
        if v['target']=='ucrt64':
            if not packages.unpack((n,dict(filename=n,**v))):raise ValueError('Unpack failed '+n)
        elif v['target']=='opencv4':
            marker=dep/'opencv4'/(n+'.done')
            if marker.exists() and marker.read_text().strip()==v['sha256']:continue
            from archive import extract
            extract(n,'opencv4',v['sha256'])
            marker.write_text(v['sha256'])
        else:raise ValueError(n)
    for name in sources.sources:sources.unpack(name)
    print('Extracted native dependencies',flush=True)
def extract_sources(archives,fetch=False):
    package=archives/'isis-asp.tar.gz'
    target=w/'sources'/('ISIS3-'+commit)/'isis'
    if not package.exists() and fetch:
        archives.mkdir(parents=True,exist_ok=True)
        url=f'https://codeload.github.com/oleg-alexandrov/ISIS3/tar.gz/{commit}'
        subprocess.run(['curl','-fsSL','--proto','=https','--retry','3',url,'-o',str(package)],check=True)
    if sha(package)!=isis_sha:raise ValueError('Unexpected ISIS source archive')
    if not target.exists():
        with tarfile.open(package) as f:f.extractall(w/'sources',filter='data')
    if not (target/'src/base/apps/spiceinit/main.cpp').is_file():raise ValueError('Missing ISIS source')
    print('ISIS_SOURCE='+str(target),flush=True)
    return target
if __name__=='__main__':
    p=argparse.ArgumentParser()
    p.add_argument('--archives',type=Path,default=w/'net')
    p.add_argument('--fetch',action='store_true')
    p.add_argument('--upstream',action='store_true')
    opt=p.parse_args()
    folder=opt.archives.resolve()
    if opt.upstream:extract_sources(folder,opt.fetch)
    run(folder,opt.fetch)
