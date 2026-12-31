"""Independent equatorial ray intersections for the Mars relief probe.

Read signed MOLA samples with GDAL, without calling ISIS. Along latitude zero
the bilinear height field is piecewise linear in longitude. The radius of
the ray x = a + slope*y is a/(cos(lon)-slope*sin(lon)), strictly convex on
each interval here. Include interior minima so a narrow hill cannot disappear
between the grid posts, then bisect the earliest crossing.
"""
from pathlib import Path
import hashlib, math, re, struct
import numpy as np
from osgeo import gdal

HEIGHTS=(.0001,.001,.01,.1,.2,1.)
SLOPES=(-.04,-.02,-.01,-.0074,-.003,-.0019,-.001,-.0001,0.,.0001,.001,.002,.003,.004,.005,.01,.02,.04)

def profile(path):
    gdal.UseExceptions()
    with path.open('rb') as f:
        label=f.read(65536)
        if not re.search(rb'ProjectionName\s*=\s*SimpleCylindrical',label):
            raise ValueError('Expected cylindrical model')
        def field(key,body=label):
            return float(re.search(rb'\b'+key+rb'\s*=\s*([-+.\d]+)',body)[1])
        table=label.split(b'ShapeModelStatistics',1)[1]
        if field(b'Bytes',table)!=16 or table.find(b'MinimumRadius')>table.find(b'MaximumRadius'):
            raise ValueError('Expected radius limits')
        f.seek(int(field(b'StartByte',table))-1)
        low,high=struct.unpack('<dd',f.read(16))
    ds=gdal.Open(str(path))
    band=ds.GetRasterBand(1)
    tx,dx,rx,ty,ry,dy=ds.GetGeoTransform()
    r=field(b'EquatorialRadius')
    if (rx or ry or dx<=0 or dy>=0 or field(b'CenterLongitude')!=180 or
        not 3300<low<high<3450 or band.DataType!=gdal.GDT_Int16):
        raise ValueError('Different MOLA grid')
    u0=(-r*math.pi-tx)/dx-.5
    v=-ty/dy-.5
    i,j=math.floor(u0),math.floor(v)
    n=math.ceil(math.radians(15)*r/dx)+2
    raw=band.ReadAsArray(i,j,n,2)
    if i<0 or raw.shape!=(2,n) or np.min(raw)<-32752:
        raise ValueError('Missing equatorial profile')
    data=(band.GetOffset()+band.GetScale()*((1-(v-j))*raw[0]+(v-j)*raw[1]))/1000
    lon=(np.arange(i,i+n)-u0)*dx/r
    if min(data)<low or max(data)>high or not lon[0]<=0<lon[1]:
        raise ValueError('Wrong MOLA range')
    data[0]=np.interp(0.,lon,data)
    lon[0]=0
    return lon,data,high,hashlib.sha256(raw.astype('<i2').tobytes()).hexdigest()

def first(lon,radii,high,h,q):
    a=radii[0]+h
    m=np.diff(radii)/np.diff(lon)
    k=m*math.hypot(1.,q)/a
    theta=np.arctan(k/np.sqrt((1+np.hypot(1.,2*k))/2))-math.atan(q)
    interior=theta[(theta>lon[:-1])&(theta<lon[1:])]
    nodes=np.sort(np.concatenate((lon,interior)))
    residual=a/(np.cos(nodes)-q*np.sin(nodes))-np.interp(nodes,lon,radii)
    if residual[0]<=0 or residual[-1]+radii[-1]<=high or nodes[-1]+math.atan(q)<=0:
        raise ValueError('Ray segment does not enclose all possible hits')
    indices=np.flatnonzero(residual<=0)
    if not indices.size:return None
    n=indices[0]
    left,right=nodes[n-1:n+1]
    for _ in range(54):
        t=(left+right)/2
        if a/(math.cos(t)-q*math.sin(t))>np.interp(t,lon,radii):left=t
        else:right=t
    return float(a*math.sin(right)/(math.cos(right)-q*math.sin(right)))

def reference(kit):
    lon,rows,high,digest=profile(kit/'data/base/dems/molaMarsPlanetaryRadius0005.cub')
    return dict(radius_km=float(rows[0]),profile_sha256=digest,posts=len(rows),
                traces=[[h,q,first(lon,rows,high,h,q)] for h in HEIGHTS for q in SLOPES])

def sweep(kit):
    """Denser build-host test. A negative expected Y denotes a ray missing the terrain."""
    lon,rows,high,_=profile(kit/'data/base/dems/molaMarsPlanetaryRadius0005.cub')
    for h in (.0001,.0005,.001,.003,.01,.02,.05,.1,.15,.2,.25,.3,.4,.6,.8,1.,1.5,2.):
        for step in range(-200,201):
            q=step*.0001
            y=first(lon,rows,high,h,q)
            yield h,q,-1 if y is None else y

if __name__=='__main__':
    import argparse,json
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('kit',type=Path)
    parser.add_argument('output',type=Path)
    parser.add_argument('--sweep',action='store_true',help='Generate expected.txt for terrain_sweep.cpp')
    args=parser.parse_args()
    if args.sweep:
        np.savetxt(args.output,list(sweep(args.kit)),fmt='%.17g')
    else:
        args.output.write_text(json.dumps(reference(args.kit),allow_nan=False,indent=1)+'\n')
