"""Supplementary data from official USGS mission-specific archive entries."""
from supplement import *
import collections
def selection(k):
    p=Path(k)
    if k.startswith('galileo/calibration/') and p.suffix=='.sav':return True # text instrument tables
    if k.startswith('cassini/calibration/vims/RC19/'):
        return p.suffix=='.cub'
    if k.startswith('clementine1/calibration/nir/nirorbitflats/nir_orbflat_284_'):return True
    if k.startswith('clementine1/calibration/nir/nirmodeflats/') and '_284_' in k:return True
    return False
def add(entries,total=750*2**20):
    records={k:v for k,v in entries.items() if v['bytes'] and not (data/k).is_file()}
    sizes=collections.Counter()
    for k,v in records.items():
        assert re.fullmatch(r'[\w\-+./]+',k) and '..' not in k
        sizes[k.split('/')[0]]+=v['bytes']
    print(len(records),sum(sizes.values()),sizes.most_common(),flush=True)
    assert sum(sizes.values())<total
    if '--get' in sys.argv:
        with concurrent.futures.ThreadPoolExecutor(5) as pool: hashes=list(pool.map(acquire,records.items()))
        if not all(hashes):sys.exit(2)
        print('Acquired',len(records),flush=True)
if __name__=='__main__':
    items={k:v for k,v in json.loads((build/'supplemental.json').read_bytes()).items() if selection(k)}
    if '--extra' in sys.argv:
        for k in sys.argv[sys.argv.index('--extra')+1:]:items[k]=listing(k)[k]
    add(items)
