"""Verify both returned sky maps against the exact rational tile calculation.

Load the trace from the retained local release only. The trace is Linux
instrumentation at every historical outlier, including direct camera samples.
"""
import sys,json,math
from pathlib import Path
from fractions import Fraction
import numpy as np
from osgeo import gdal
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'tests'))
from inventory import readplan
from pixels import scan
from package_identity import filehash
from warp_review import SKY,require

def bilinear(row):
    x,y,lo,top,hi,bottom=(int(v) for v in row[:6])
    require(lo<=x<=hi and top<=y<=bottom and hi>lo and bottom>top,'Bad rectangle')
    u=Fraction(x-lo,hi-lo)
    v=Fraction(y-top,bottom-top)
    def axis(z):
        a,b,c,d=(Fraction.from_float(float(f)) for f in z)
        return float(((1-u)*a+u*b)*(1-v)+((1-u)*c+u*d)*v)
    return axis(row[6:10]),axis(row[10:14])

def verify(root,batch):
    gdal.UseExceptions()
    gdal.SetConfigOption('GDAL_PAM_ENABLED','NO')
    folder=root/'validation/evidence/round10'
    trace=folder/'sky-analysis.npz'
    require(filehash(trace)==(folder/'sky-trace.sha256').read_text().strip(),'Unexpected trace')
    with np.load(trace,allow_pickle=False) as z:
        x,y,old,new,direct,coords,orig,ref=[z[k] for k in (
            'x','y','old','new','direct','direct_coords','original','new_record')]
    require(len(x)==32118 and len(y)==len(x) and np.array_equal(orig[:,:14],ref[:,:14])
            and np.array_equal(ref[:,:2],np.column_stack((x,y))),'Incomplete or unmatched control points')
    exact=np.array([bilinear(t) for t in ref])
    require(np.array_equal(exact,ref[:,14:]),'High precision differs from exact bilinear coordinates')
    corner=((ref[:,2]==x)|(ref[:,4]==x))&((ref[:,3]==y)|(ref[:,5]==y))
    require(int(corner.sum())==1056 and np.array_equal(exact[corner],coords[corner])
            and np.array_equal(direct[corner],new[corner]),'A tile corner differs from the camera')
    controls=readplan(root)[0]['warp_review']['controls'][SKY]
    def image(mode):
        f=batch/'warp'/SKY/mode/'sky.cub'
        require(f.resolve().is_relative_to(batch.resolve()) and not f.is_symlink()
                and scan(f)==controls[mode]['pixels'],'Sky cube differs from Linux '+mode)
        cube=gdal.Open(str(f))
        return cube.GetRasterBand(1).ReadAsArray()
    legacy=image('legacy')
    current=image('extended')
    require(legacy.shape==current.shape and np.array_equal(legacy[y-1,x-1],old)
            and np.array_equal(current[y-1,x-1],new),'Returned sky samples differ from the trace')
    # Check the full image in stripes so every outlier, including changes
    # to special pixels, is accounted for exactly once.
    at=0
    for start in range(0,len(current),128):
        a,b=[v[start:start+128].astype('f8') for v in (legacy,current)]
        require(np.all(np.isfinite(a)&np.isfinite(b)) and
                not np.any((a!=b)&((np.abs(a)>1.e30)|(np.abs(b)>1.e30))),'Special pixel changed')
        rows,cols=np.where(np.abs(a-b)>np.maximum(2.e-6,2.e-6*np.maximum(np.abs(a),np.abs(b))))
        stop=at+len(rows)
        require(np.array_equal(x[at:stop],cols+1) and np.array_equal(y[at:stop],rows+1+start),
                'Changed outlier list')
        at=stop
    require(at==len(x),'Incomplete set of changed pixels')
    i=int(np.argmax(np.abs(old-new)))
    return dict(samples=int(current.size),verified=at,corners=int(corner.sum()),
                max_legacy_coordinate_error=float(np.max(np.abs(orig[:,14:]-exact))),
                max_extended_coordinate_error=float(np.max(np.abs(ref[:,14:]-exact))),
                worst=dict(sample=int(x[i]),line=int(y[i]),old=float(old[i]),
                           new=float(new[i]),direct=float(direct[i])))
if __name__=='__main__':print(json.dumps(verify(*(Path(k).resolve() for k in sys.argv[1:])),indent=1))
