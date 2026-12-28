"""Restore public frame camera pointing catalogs for the additional mission cases."""
from missiondata import *
items={}
for name in ('viking1','viking2','voyager1','voyager2','hayabusa','hayabusa2'):
    for key,v in listing(name+'/kernels/ck/').items():
        if not key.endswith(('.bc','.db','.conf')):continue
        if name=='hayabusa2' and key.endswith('.bc') and not key.endswith('2015_v02.bc'):continue
        items[key]=v
if __name__=='__main__':
    target='hayabusa2/kernels/tspk/de430.bsp'
    meta=listing('hayabusa2/kernels/tspk/')[target]
    shared=data/'base/kernels/spk/de430.bsp'
    # USGS publishes identical 8 MiB multipart copies under both missions.
    if shared.exists() and meta['bytes']==shared.stat().st_size:
        sums=hashlib.md5()
        with shared.open('rb') as stream:
            while part:=stream.read(8*2**20):sums.update(hashlib.md5(part).digest())
        if '--get' in sys.argv and sums.hexdigest()==meta['etag'].split('-')[0]:
            copy(shared,data/target)
    items[target]=meta
    add(items,500*2**20)
