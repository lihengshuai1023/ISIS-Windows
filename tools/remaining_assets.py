"""Calibration darks and flight arcs needed for the additional upstream fixtures."""
from missiondata import *
from data import rolling
# MiddleTemperatureFpa and spacecraft clock at the start of each WAC exposure.
exposures=[('UV_Offset56',-1.75,274219335),('COLOR_Offset56',-1.75,274219335),
           ('BW_643_Mode3_Offset64',-10.96,293587892),('UV_Offset68',-23.33,282685253),
           ('COLOR_Offset56',-24.90,270763191)]
def select():
    files={}
    meta=json.loads((build/'supplemental.json').read_bytes())
    for mode,temp,clock in exposures:
        candidates={}
        for path in meta:
            m=re.fullmatch(r'lro/calibration/wac_darks/WAC_'+mode+r'_(-?\d+)C_(\d+)T_Dark\.(\d+)\.cub',path)
            if m:
                t,s,v=map(int,m.groups())
                candidates.setdefault(t,[]).append((abs(clock-s),-v,path))
        selected=sorted(candidates,key=lambda t:(abs(t-temp),t))[:2]
        assert len(selected)==2
        for t in selected:
            name=min(candidates[t])[2]
            files[name]=meta[name]
    for name in ('cassini/kernels/fk/cas_v40.tf','cassini/kernels/spk/090423R_SCPSE_09028_09075.bsp'):
        files[name]=listing(name)[name]
    for name in ('cassini/kernels/ck/09031_09036ra.bc','odyssey/kernels/ck/m01_sc_ext2.bc','odyssey/kernels/spk/m01_ext2.bsp'):
        files[name]=listing(name.rsplit('/',1)[0]+'/')[name]
    return files
if __name__=='__main__':
    selected=select()
    update(build/'extra-assets.json',json.dumps(selected,sort_keys=True,indent=1))
    add(selected,300*2**20)
    if '--get' in sys.argv:
        clock=sorted((data/'odyssey/kernels/sclk').glob('*.tsc'))[-1].name
        rolling('odyssey','ck','m01_sc_*.bc','kernels',clock)
        rolling('odyssey','spk','m01_*.bsp')
