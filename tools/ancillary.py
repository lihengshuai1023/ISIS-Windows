"""Additional camera-specific clock indices, Cassini flats and LROC darks."""
from supplement import *
import collections
meta=json.loads((build/'supplemental.json').read_bytes())
also_fetched={k.split('/')[0]:k for k in sorted(meta) if '/kernels/sclk/' in k and k.endswith('.tsc')}
def needed(k):
    p=k.split('/')
    if len(p)<3 or not p[-1] or any(s.startswith('.') or ':' in s or s.endswith((' ','.')) for s in p):return False
    if p[0] in ('lro','kplo','apollo15','base','mro') and '/kernels/' in k:return False
    if '/kernels/sclk/' in k and k.lower().endswith(('.tsc','.db','.conf')):return k!=also_fetched.get(p[0]) and not (data/k).exists()
    if k.startswith('chandrayaan1/bandBin/'):return k.endswith('.pvl')
    if k.startswith('cassini/calibration/slope/flat/'):return k.endswith(('.cub','.tab'))
    if k.startswith('lro/calibration/wac_darks/WAC_COLOR_Offset56_'):
        return k.endswith('.cub') and k.split('/')[3].split('_')[3] in ('-2C','-1C','0C','1C','2C','3C','6C','-7C')
    return False
if __name__=='__main__':
    jobs={}
    totals=collections.Counter()
    for k,v in meta.items():
        if not v['bytes'] or not needed(k):continue
        key=k.casefold()
        if key in jobs:continue
        jobs[key]=(k,v)
        totals[k.split('/')[0]]+=v['bytes']
    ordered=sorted(jobs.values(),key=lambda it:(int('/calibration/' in it[0]),-int(it[0].startswith(('chandrayaan1','newhorizons','mgs','voyager','lro'))),it[0]))
    print(len(ordered),sum(totals.values()),totals.most_common(6),flush=True)
    if '--get' in sys.argv:
        assert sum(totals.values())<2.5*2**30
        with concurrent.futures.ThreadPoolExecutor(4) as pool:hashes=list(pool.map(acquire,ordered))
        print('Acquired',sum(map(bool,hashes)),'of',len(hashes))
        if not all(hashes):sys.exit(1)
