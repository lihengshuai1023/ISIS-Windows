"""Select portable official calibration assets and the DEMs used by the regression cases."""
from catalog import *
from runtime import copy
from stage import update
import re
data=out/'data'
dems={'Moon':'ldem_128ppd_Mar2011_clon180_radius_pad.cub','Mars':'molaMarsPlanetaryRadius0005.cub',
      'Ceres':'Ceres_Dawn_FC_HAMO_DTM_DLR_Global_60ppd_Oct2016_prep.cub'}
def wanted(k):
    parts=k.split('/')
    m=parts[0]
    if len(parts)<3 or not parts[-1] or any(s.startswith('.') or ':' in s or s.strip()!=s or s.endswith('.') for s in parts):return False
    if (data/k).is_file() and ((data/k).stat().st_size==meta[k]['bytes'] or not (w/'assets'/k).is_file()):return False
    if parts[1]=='dems':return parts[-1] in dems.values()
    if parts[1]=='kernels':
        if parts[2]=='spk':return parts[-1] in ('mro_psp7.bsp','msgr_20040803_20150430_od431sc_2.bsp')
        if (m in ('mro','lro','base') or parts[2]=='sclk') and k.endswith(('.db','.conf')):return False
        if parts[2]=='sclk' and k.endswith('.tsc'):return k==latest[m]
        return k.lower().endswith(('.tf','.ti','.tls','.tsc','.tpc','.db','.conf','.pvl','.txt','.ker'))
    if k.startswith(('clementine1/calibration/nir/nirmodeflats/','clementine1/calibration/nir/nirorbitflats/')):return False
    if k.startswith('lro/calibration/') and parts[2] in ('nac_darks','wac_darks'):return False
    if k.startswith('cassini/calibration/vims/') and len(parts)>4 and parts[3]!='flatfield':return False
    if k.startswith('cassini/calibration/slope/flat/'):return False
    if parts[0]=='apollo15':return False
    return not k.lower().endswith(('.sav','.exe','.sh','.bat','.pdf','.zip','.bz2','.tar','.gz','.tgz','.old','.bak','.so','.py','.proc','.pro'))
def acquire(item):
    k,meta=item
    try:
        sha=download(item)
        if not (data/k).exists():copy(w/'assets'/k,data/k)
        return sha
    except Exception as e:print('FAILED',k,str(e)[:155],flush=True)
def index():
    text='Object = Dem\n'
    for body,name in dems.items():
        if (data/'base/dems'/name).is_file():
            text+=f'  Group = Selection\n    Match = ("Instrument", "TargetName", "{body.upper()}")\n    File = ("base", "dems/{name}")\n  End_Group\n'
    update(data/'base/dems/kernels.0001.db',text+'End_Object\nEnd\n')
if __name__=='__main__':
    meta=json.loads((build/'supplemental.json').read_bytes())
    latest={}
    for k in sorted(meta):
        if '/kernels/sclk/' in k and k.endswith('.tsc'):latest[k.split('/')[0]]=k
    jobs={}
    for k,v in meta.items():
        if not v['bytes'] or not wanted(k):continue
        key=k.casefold()
        if key in jobs:print('Case conflict',k,jobs[key][0],flush=True);continue
        jobs[key]=(k,v)
    jobs=sorted(jobs.values(),key=lambda pair:(-pair[1]['bytes'] if pair[1]['bytes']>200000000 else 0,pair[0]))
    size=sum(v['bytes'] for k,v in jobs)
    print('File count',len(jobs),'bytes',size,flush=True)
    if '--get' in sys.argv:
        assert size<9*2**30
        with concurrent.futures.ThreadPoolExecutor(7) as pool:hashes=list(pool.map(acquire,jobs))
        update(build/'supplement-hashes.json',json.dumps({k:h for (k,v),h in zip(jobs,hashes) if h},sort_keys=True))
        index()
        print('Verified',sum(bool(h) for h in hashes),'of',len(jobs))
        if not all(hashes):sys.exit(1)
