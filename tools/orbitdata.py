"""Fetch only public flight arcs referenced in the extended test suite."""
from missiondata import *
arcs={
 'mgs/kernels/ck/':r'mgs_sc_(ab1|map2)\.bc',
 'mgs/kernels/spk/':r'mgs_(ab1|map2)\.bsp',
 'mro/kernels/ck/mro_sc_psp_1601':r'19_160125\.bc',
 'odyssey/kernels/ck/':r'm01_sc_map(1_v2|2|5)\.bc',
 'odyssey/kernels/spk/':r'm01_map(1_v2|2|5)\.bsp',
 'hayabusa/kernels/tspk/':r'(kernels\.0002\.db|.*\.bsp)',
 'hayabusa/kernels/spk/':r'(kernels\.0002\.db|amica_kernels.0001.db|kernels\.0001\.conf|.*\.bsp)',
 'hayabusa2/kernels/tspk/':r'(216.*\.bsp|kernels\.0002\.db)',
 'hayabusa2/kernels/spk/':r'(kernels\.0009\.db|hyb2_201.*\.bsp)',
 'messenger/kernels/tspk/':r'(kernels\.0003\.db|de423s.bsp)',
 'messenger/kernels/ck/':r'(.*\.bc|.*\.db|.*\.conf)',
 'apollo17/reseaus/':r'.*\.pvl',
 'viking1/kernels/spk/':r'(.*\.bsp|.*\.db)',
 'viking2/kernels/spk/':r'(.*\.bsp|.*\.db)',
 'voyager1/kernels/spk/':r'(.*\.bsp|.*\.db)',
 'voyager2/kernels/spk/':r'(.*\.bsp|.*\.db)'}
def select(spec):
    items={}
    for prefix,rx in spec.items():
        entries={k:v for k,v in listing(prefix).items() if re.fullmatch(rx,k[len(prefix):])}
        if not entries:raise KeyError(prefix)
        items.update(entries)
    return items
if __name__=='__main__':
    candidates=select(arcs)
    update(build/'orbit-files.json',json.dumps(candidates,sort_keys=True))
    add(candidates,2200*2**20)
