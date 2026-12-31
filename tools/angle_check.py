"""Create independent correctly rounded reference values, not from either Windows DLL."""
from layout import *
from stage import update
import math,mpmath as mp,random

def rotation_vectors():
    # Keep the old 20,980 checks intact. Exercise extended range reduction,
    # both ends of the asin and acos intervals, and both scaling paths in hypot.
    mp.mp.dps=90
    rng=random.Random(23955)
    def near(x):
        return (math.nextafter(x,-math.inf),x,math.nextafter(x,math.inf))
    def record(name,inputs,precision):
        args=[mp.mpf(v)for v in inputs]
        exact=precision(*args)
        return [name,*[v.hex() for v in inputs],float(exact).hex()]
    values=[]
    for k in (1,2,5,10,20,100,123456,63661977):
        values.extend(v for s in (1,-1)for v in near(s*k*math.pi/2) if abs(v)<=1.e8)
    values.extend([1.e8,-1.e8,16.0,-16.0])
    values.extend(rng.uniform(-1.e8,1.e8) for _ in range(2048))
    rows=[]
    for v in values:
        for name in ('sin','cos'):rows.append(record(name,[v],getattr(mp,name)))
    inverse=[v for a in (0.0,2.**-26,0.125,0.25,0.5,0.75,0.921875,0.953125,0.96875,1.)
             for sign in (-1,1) for v in near(sign*a) if abs(v)<=1.]
    inverse.extend(rng.uniform(-1,1) for _ in range(2048))
    for v in inverse:
        for name in ('asin','acos'):rows.append(record(name,[v],getattr(mp,name)))
    for k in (-1074,-1040,-1022,-650,-460,-459,-458,-1,0,22,510,511,512,980,1023):
        x=math.ldexp(1.,k)
        for y in (0.,x,-x,x*0.5,-x*0.75,x*2.**-54):
            rows.append(record('hypot',[x,y],mp.hypot))
    for _ in range(2048):
        x=math.ldexp(rng.uniform(-1.,1.),rng.randrange(-1000,1000))
        y=x*rng.uniform(-2.,2.)
        rows.append(record('hypot',[x,y],mp.hypot))
    update(build/'rotation-reference.json',json.dumps(dict(method='mpmath 90 dps',version=mp.__version__,
           records=rows),separators=(',',':'))+'\n')
    print('Independent rotation references',len(rows),flush=True)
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
if __name__=='__main__':
    generate()
    rotation_vectors()
