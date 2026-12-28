"""Get the official inputs for the rest of the Makefile cases including invalid-input tests."""
from layout import *
from official import index,download,base
from stage import update
import collections,hashlib,sys,re,shutil,concurrent.futures
def remaining():
    used={c['source'] for c in json.loads((build/'official_cases.json').read_bytes())}
    return [str(p.parent.relative_to(src.parent)) for p in sorted(src.glob('src/*/apps/*/tsts/*/Makefile')) if str(p.parent.relative_to(src.parent)) not in used]
def selected():
    paths=set(remaining())
    def ok(k,v):
        if '/input/' not in k or k.split('/input/')[0] not in paths or not v['bytes']:return False
        if k.lower().endswith(('.diff','.md5','.tol','.sha256','~')):return False
        if not re.fullmatch(r'[\w/ .()+,@-]+',k) or '..' in Path(k).parts or k.startswith('/'):return False
        return Path(k).suffix.lower() not in ('.sh','.exe','.lnk','.com','.cmd','.dll','.js','.ps1','.csh','.bat','.pl','.py','.so')
    db=index()
    data={k:v for k,v in db.items() if ok(k,v)}
    name='isis/src/messenger/unitTestData/EW0031509051D.cub'
    data[name]=db[name]
    return data
def fetch():
    root=w/'official'
    selected_files=selected()
    existing={}
    for k,v in index().items():
        if k.startswith('isis/src/') and '..' not in k.split('/') and (root/k).is_file() and (root/k).stat().st_size==v['bytes']:
            existing[(v['etag'],v['bytes'])]=root/k
    batches=collections.defaultdict(list)
    for k,v in selected_files.items():batches[(v['etag'],v['bytes'])].append(k)
    print('Cases left',len(remaining()),'inputs',len(selected_files),'new MiB',
          sum(size for tag,size in batches if (tag,size) not in existing)//2**20,flush=True)
    if '--get' not in sys.argv:return
    def retrieve(item):
        key,paths=item
        donor=existing.get(key)
        if donor is not None:
            for path in paths:
                dest=root/path
                dest.parent.mkdir(exist_ok=True,parents=True)
                if not dest.exists():shutil.copyfile(donor,dest)
        first=paths[0]
        try:sha=download((first,selected_files[first]),base)
        except Exception as err:
            print('INCOMPLETE',first,str(err)[-140:],flush=True)
            return {}
        for same in paths[1:]:
            dest=root/same
            dest.parent.mkdir(exist_ok=True,parents=True)
            if not dest.is_file():shutil.copyfile(root/first,dest)
            with dest.open('rb') as f:
                if hashlib.file_digest(f,'sha256').hexdigest()!=sha:raise ValueError(same)
        return {k:dict(**selected_files[k],sha256=sha) for k in paths}
    files={}
    with concurrent.futures.ThreadPoolExecutor(4) as pool:
        for group in pool.map(retrieve,batches.items()):files.update(group)
    update(build/'remaining-inputs.json',json.dumps(files,indent=1,sort_keys=True))
    print('Verified',len(files),'of',len(selected_files),flush=True)
    if len(files)!=len(selected_files):raise RuntimeError('Some official input files are unavailable')
if __name__=='__main__':fetch()
