"""Build the image-specific kernel databases after the public flight arcs are present."""
from data import *
def generate():
    for name,prefix in [('mgs','mgs'),('odyssey','m01'),('mro','mro')]:
        k=data/name/'kernels'
        clock=sorted((k/'sclk').glob('*.tsc'))[-1].name
        rolling(name,'ck',prefix+'_sc_*.bc','kernels',clock)
        rolling(name,'spk',prefix+'_*.bsp')
    if (data/'messenger/kernels/spk').is_dir():
        rolling('messenger','spk','msgr_*.bsp')
if __name__=='__main__':generate()
