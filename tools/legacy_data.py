"""Small extra geometry and calibration assets explicitly named in older labels."""
from missiondata import *
meta=json.loads((build/'supplemental.json').read_bytes())
items={}
for key,entry in meta.items():
    if key.startswith(('viking1/calibration/','viking2/calibration/')) and key.endswith('.sav'):items[key]=entry
    if key.startswith('clementine1/calibration/nir/nirmodeflats/strip015_set4_061_065_33_a_'):
        items[key]=entry
for folder in ('fk','sclk','ik','iak'):
    for key,entry in listing('mro/kernels/'+folder+'/').items():
        if key.endswith(('.tf','.tsc','.ti')) and not any(p.startswith('.') for p in key.split('/')):
            items[key]=entry
if __name__=='__main__':add(items,32*2**20)
