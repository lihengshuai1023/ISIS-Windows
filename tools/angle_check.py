"""Create independent correctly rounded reference values, not from either Windows DLL."""
from layout import *
from stage import update
import math,mpmath as mp
def generate():
    mp.mp.dps=90
    vals=[]
    for k in range(-10,11):
        x=k*math.pi/2
        if x:vals.extend([math.nextafter(x,-math.inf),x,math.nextafter(x,math.inf)])
    for x in [0.0625,0.0608,0.787,0.855469,1.0,2.0,2**-28,2**-54,2**-200,16.]:
        for y in (x,math.nextafter(x,0.0)):vals.extend([-y,y])
    seed=191
    for i in range(4096):
        seed=(1664525*seed+1013904223)%(2**32)
        vals.append((seed-2**31)*2**-31*16.)
    records=[]
    for x in vals:
        y=x*x-3.2
        high=mp.mpf(x)
        results=[float(f(high)) for f in (mp.sin,mp.cos,mp.tan,mp.atan)]
        results.append(float(mp.atan2(high,mp.mpf(y))))
        records.append([v.hex() for v in [x,y,*results]])
    update(build/'angle-reference.json',json.dumps(dict(method='mpmath 90 dps',version=mp.__version__,
            columns=['x','y','sin(x)','cos(x)','tan(x)','atan(x)','atan2(x,y)'],records=records),
            separators=(',',':'))+'\n')
    print('Independent reference',len(records)*5,'values',flush=True)
if __name__=='__main__':generate()
