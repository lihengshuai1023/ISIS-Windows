"""Collect the official test input fixtures, de-duplicating identical public files.
Never execute test makefiles. They only describe parameters for the test planner.
"""
from layout import *
from catalog import listing,download
from stage import update
import concurrent.futures,collections,hashlib,os,re,sys,shutil,threading
root=w/'official'
base='isis_testData/'
def index():
    file=build/'test_index.json'
    if not file.exists():update(file,json.dumps(listing('isis/src/',False,base),indent=1))
    return json.loads(file.read_bytes())
def choose():
    db=index()
    groups=collections.defaultdict(dict)
    for key,meta in db.items():
        if '/apps/' not in key or '/input/' not in key or key.endswith(('.DIFF','.md5','.sha256')):continue
        if not meta['bytes'] or key.endswith('/'):continue
        d=Path(key.split('/input/')[0])
        if not (src.parent/d/'Makefile').is_file():continue
        if len(d.parts)!=7 or d.parts[3]!='apps' or d.parts[5]!='tsts':continue
        if not re.fullmatch(r"[\w/ .()+,@-]+",key) or '..' in Path(key).parts:continue
        if Path(key).suffix.lower() in ('.bat','.cmd','.exe','.dll','.so','.py','.pl','.sh','.csh','.ps1','.js','.lnk','.com'):continue
        groups[d][key]=meta
    sizes={p:sum(x['bytes'] for x in files.values()) for p,files in groups.items()}
    items={}
    seen=set()
    cases=set()
    for d,n in sorted(sizes.items(),key=lambda kv:(kv[1],str(kv[0]))):
        app=d.parts[4]
        if n>25*2**20 and app in seen:continue
        if n>275*2**20:continue
        seen.add(app)
        cases.add(str(d))
        items.update(groups[d])
    print('Official inputs',len(seen),'apps',len(cases),'cases',len(items),'files',flush=True)
    update(build/'test_selected.json',json.dumps(items,indent=1))
    return items

def collect(items):
    buckets=collections.defaultdict(list)
    for path,meta in items.items():
        buckets[(meta['etag'],meta['bytes'])].append(path)
    print('Unique',len(buckets),sum(k[1] for k in buckets)//1024**2,'MiB',flush=True)
    if '--get' not in sys.argv:return
    def fetch(job):
        group,paths=job
        key=paths[0]
        try:
            sha=download((key,items[key]),base)
            for alias in paths[1:]:
                dest=root/alias
                dest.parent.mkdir(exist_ok=True,parents=True)
                if not dest.exists():os.link(root/key,dest)
            return {p:sha for p in paths}
        except Exception as e:
            print('Download failed',key,e,flush=True)
            return {}
    result={}
    with concurrent.futures.ThreadPoolExecutor(6) as pool:
        for files in pool.map(fetch,buckets.items()):result.update(files)
    update(build/'official.sha.json',json.dumps(result,sort_keys=True,indent=1))
    print('Completed',len(result),'of',len(items),flush=True)
if __name__=='__main__':collect(choose())
