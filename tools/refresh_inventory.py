"""Verify the old and current LRO inventory independently of isisdataeval before re-baselining."""
from layout import build,out,w,linux
from reference import run
import argparse,hashlib,json,shutil,os
from pathlib import Path
from package_identity import filehash

KEY='S-kernel-list'
ADDED=('ck/moc42r_2009181_2009213_v14.bc','ck/lrolc_2009181_2009213_v10.bc',
       'ck/moc_kernels.0002.db','ck/lroc_kernels.0002.db','sclk/lro_clkcor_2021159_v00.tsc',
       'spk/kernels.0002.db','spk/fdf29r_2009182_2009213_v01.bsp')
ADDED=sorted('lro/kernels/'+s for s in ADDED)
def measure(files):
    # The independent on-disk control expects existing regular files, with no
    # aliases. Relative paths and file sizes are compared for every CSV row.
    rows={k:[k,'true',k,'false',k,v] for k,v in files.items()}
    digest=hashlib.sha256(json.dumps(rows,sort_keys=True,separators=(',',':')).encode()).hexdigest()
    return dict(rows=len(rows),bytes=sum(files.values()),inventory_sha256=digest)
def get(p):return json.loads(p.read_bytes())
def check(result,expected):
    if result['status']!='PASS' or result['id']!=KEY:raise ValueError('Failed Linux inventory')
    ref=result['reference']
    if ref['files']['files.csv']['content']!=expected:raise ValueError('Mismatch between disk and CSV inventory')
    nums=dict(ref['stdout']['numbers'])
    if (nums.pop('totaldatafiles')!=expected['rows'] or nums.pop('totalinstallsize')!=expected['bytes']
        or abs(nums.pop('totalvolumesize')-expected['bytes']/2**30)>1e-12):
        raise ValueError('Mismatch between disk and volume statistics')
    return nums

def main(apply):
    dest=build/'inventory-check'
    base=w/'results/processing'
    previous=dest/'previous'
    for folder,source in ((previous,base),(dest/'detection',build/'replay')):
        folder.mkdir(exist_ok=True,parents=True)
        for suffix in ('.json','.log'):
            p=folder/(KEY+suffix)
            if not p.exists():shutil.copy2(source/p.name,p)
    old=get(previous/(KEY+'.json'))
    prior=get(dest/'detection'/(KEY+'.json'))
    if prior['status']!='REVIEW' or prior['id']!=KEY:raise ValueError('No initial discrepancy saved')
    files={}
    for path in (out/'data/lro').rglob('*'):
        if path.is_symlink():raise ValueError('Unexpected symlink')
        if path.is_file() and path.name!='.DS_Store':
            files[path.relative_to(out/'data').as_posix()]=path.stat().st_size
    before=measure({k:v for k,v in files.items() if k not in ADDED})
    now=measure(files)
    if now['rows']-before['rows']!=7 or before['bytes']>=2**31 or now['bytes']<2**31:
        raise ValueError('Unexpected LRO file set')
    rest=check(old,before)
    refreshed=dest/'refreshed'
    new,=run([old['case']],'processing',threads=1,force=True,output_directory=refreshed)
    if rest!=check(new,now):raise ValueError('Unexpected change in the DBS or other counters')
    data=dict(id=KEY,previous=before,current=now,other_counters=rest,
              added={'data/'+k:[files[k],filehash(out/'data'/k)] for k in ADDED},
              application_sha256=filehash(linux/'bin/isisdataeval'),
              comparison='LRO relative names, regular-file status, targets, file sizes and totals checked against the filesystem. Seven additional entries for orbit selection.')
    (dest/'control.json').write_text(json.dumps(data,indent=1)+'\n')
    print('LRO inventory',before['rows'],before['bytes'],'->',now['rows'],now['bytes'],flush=True)
    if apply:
        for suffix in ('.log','.json'):
            f=base/(KEY+suffix)
            tmp=f.with_suffix('.refresh')
            shutil.copy2(refreshed/f.name,tmp)
            os.replace(tmp,f)
if __name__=='__main__':
    p=argparse.ArgumentParser()
    p.add_argument('--apply',action='store_true')
    main(p.parse_args().apply)
