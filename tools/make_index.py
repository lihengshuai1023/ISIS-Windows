import os,sys
from pathlib import Path
import pyspiceql as q
cache=Path(os.environ['SPICEQL_CACHE_DIR'])
cache.mkdir(parents=True,exist_ok=True)
print(q.getConfigDirectory(),flush=True)
q.create_database(sys.argv[1:])
for m in ['mgs','mro','newhorizons','base','lro','voyager1','chandrayaan1']:
    print(m,str(q.searchForKernelsets([m],['sclk','lsk'],0,0,['reconstructed'],['reconstructed'],False))[:220],flush=True)
print('DB generated',flush=True)
