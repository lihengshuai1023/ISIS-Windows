"""Size/availability index for supplementary test fixtures."""
from catalog import *
import re
def metadata(prefix):
    try:
        items=listing(prefix,False)
        print(prefix,len(items),round(sum(v['bytes'] for v in items.values())/2**20,2),flush=True)
        return items
    except Exception as e:
        print('Unavailable',prefix,e,flush=True)
        return {}
if __name__=='__main__':
    missions='mariner10 viking1 viking2 hayabusa hayabusa2 mro messenger cassini clementine1 mer mgs odyssey rolo galileo voyager1 voyager2 tgo dawn chandrayaan1 newhorizons kaguya juno rosetta mex osirisrex'.split()
    prefixes=[m+'/'+folder+'/' for m in missions for folder in ['calibration','reseaus'] if folder!='reseaus' or m in ('mariner10','viking1','viking2','voyager1','voyager2')]
    prefixes += [m+'/kernels/'+folder+'/' for m in missions if m!='mro' for folder in ('iak','fk','ik','pck','sclk')]
    prefixes += ['base/dems/','messenger/kernels/spk/msgr_20040803_20150430','base/kernels/pck/','base/kernels/fk/','base/kernels/lsk/','lro/calibration/']
    if sys.argv[1:]:prefixes=sys.argv[1:]
    metapath=build/'supplemental.json'
    assets=json.loads(metapath.read_bytes()) if metapath.exists() else {}
    with concurrent.futures.ThreadPoolExecutor(5) as pool:
        for result in pool.map(metadata,prefixes):assets.update(result)
    metapath.write_text(json.dumps(assets,sort_keys=True))
    print('Indexed',len(assets),'files')
