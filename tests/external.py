"""Create an independent kernel tree and verify the generated index across processes."""
from pathlib import Path
import os,hashlib,shutil,json
from data_environment import set_root,cache_name,rebuild,configure,HDF

def test(root,data,call,require):
    scratch=Path.cwd()
    os.environ['LOCALAPPDATA']=str(scratch/'local')
    dataset=scratch/'Test archive'
    for rel in ('base/kernels/lsk/naif0012.tls','mro/kernels/ck/mro_sc_psp_061114_061120.bc',
            'mro/kernels/spk/mro_psp1_ssd_mro110c.bsp'):
        dest=dataset/rel
        dest.parent.mkdir(parents=True,exist_ok=True)
        shutil.copyfile(data/rel,dest)
    shutil.copytree(data/'mro/kernels/sclk',dataset/'mro/kernels/sclk')
    original=root/'etc/SpiceQL'/HDF
    before=hashlib.sha256(original.read_bytes()).hexdigest()
    location=set_root(dataset)
    cache=cache_name(location)
    require(cache.is_relative_to(scratch),'Unexpected cache path')
    rebuild(location,cache,['mro'])
    saved=hashlib.sha256((cache/HDF).read_bytes()).hexdigest()
    metadata=json.loads((cache/'source.json').read_bytes())
    require(saved==metadata['sha256'],'Incomplete kernel database')
    require(before==hashlib.sha256(original.read_bytes()).hexdigest(),'Main index was modified')
    require(configure(dataset)==(location,cache),'Index not reused')
    result=call('python','-B','-I','-X','utf8',str(Path(__file__).with_name('components.py')),'reopen')
    require('MRO archive reopened' in result,'Index not readable outside creator')
    return {'index_bytes':(cache/HDF).stat().st_size,'verified':True}

def reopen(data,require):
    import pyspiceql as q
    _,hits=q.searchForKernelsets(['mro'],['ck','spk'],217189064.2,217189065.0,['reconstructed'],['reconstructed'],False)
    require(hits and all(hits.get(tag) for tag in ['ck','spk']),'Missing MRO kernels in private index')
    for tag in ['ck','spk']:
        for name in hits[tag]:
            p=data/name
            require(p.resolve().is_relative_to(data) and p.is_file(),'Unexpected MRO kernel location '+str(p))
    print('MRO archive reopened',flush=True)
    return {'tags':sorted(hits.keys())}
