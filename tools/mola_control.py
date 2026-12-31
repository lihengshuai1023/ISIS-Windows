"""Check the MOC-WA crop used by fx against the unmodified MOLA grid.

Only the oblique subset is changed by the foreground algorithm. Report
the steep-ray subset separately and require that it remains untouched.
"""
from pathlib import Path
import argparse,hashlib,json,math
import numpy as np
from osgeo import gdal
from visibility_audit import digest,require


def adapt(source):
    # Reuse the gradient bounds with the MOLA radius range and data layout.
    changes=[
        ('nx==23042&&ny==11522&&step>665&&step<666&&midlon==180&&radius==2439400&&offset==2439400&&scale==1&&high==2443897,"MDIS metadata"',
         'nx==1280&&ny==1536&&step>463&&step<464&&midlon==180&&radius==3396190&&offset==3396000&&scale==1&&high==3417362,"MOLA metadata"'),
        ('q>=-5382&&q<=4497','q>=-24280&&q<=21362'),
        ('rmin>2e6L','rmin>3.3e6L'),('2434017.99L','3371719.99L')]
    for old,new in changes:
        require(source.count(old)==1,'Review the ray solver before using the MOLA adaptation')
        source=source.replace(old,new)
    return source

def heights(kit):
    name='data/base/dems/molaMarsPlanetaryRadius0005.cub'
    index=json.loads((kit/'validation/science-data.json').read_bytes())
    dem=kit/name
    require(digest(dem)==index[name][1],'Different MOLA model')
    gdal.UseExceptions()
    ds=gdal.Open(str(dem))
    x0,dx,rx,y0,ry,dy=ds.GetGeoTransform()
    band,s=ds.GetRasterBand(1),ds.GetSpatialRef()
    radius=s.GetSemiMajor()
    require(radius==3396190 and rx==ry==0 and dx==-dy and band.GetOffset()==3396000 and
            band.GetScale()==1 and (ds.RasterXSize,ds.RasterYSize)==(46082,23042),'Unexpected MOLA map')
    # The oracle rejects any ray requiring extrapolation past these posts.
    west=int((math.radians(222-180)*radius-x0)/dx)
    north=int((y0-math.radians(24)*radius)/dx)
    nx,ny=128*10,128*12
    header=[nx,ny,x0+west*dx,y0-north*dx,dx,band.GetOffset(),band.GetScale(),radius,
            s.GetProjParm('central_meridian'),3417362]
    ary=band.ReadAsArray(west,north,nx,ny)
    require(ary.dtype==np.dtype('<i2'),'Unexpected MOLA storage')
    dataset=(' '.join(map(str,header))+'\n').encode('ascii')+ary.tobytes()
    return dataset,dict(name=name,sha256=index[name][1],header=header,window=[west,north,nx,ny],
                        values=hashlib.sha256(dataset).hexdigest())

def summarize(label,rays,delta,entry):
    look,at=rays[:,6:9],rays[:,3:6]
    factor=np.sum(at*look,axis=1)/np.sum(look*look,axis=1)
    approach=np.linalg.norm(at-factor[:,None]*look,axis=1)/3371.72
    use=approach*approach>=0.5
    require(int(use.sum())==620,'Different input geometry')
    for mask,name in ((use,'oblique'),(~use,'standard')):
        vals=delta[mask]
        entry[name]=dict(samples=len(vals),max_m=float(vals.max()),
                         rms_m=float(np.sqrt(np.mean(vals**2))),
                         over_10um=int((vals>1.e-5).sum()),
                         positions=hashlib.sha256(rays[mask,9:12].astype('<f8').tobytes()).hexdigest())
    if label.startswith('new_'):
        require(not entry['oblique']['over_10um'],'Oblique rays disagree with MOLA')


def compute(kit,folder,paths):
    from orbital_grid import check_grid
    source=adapt(Path(__file__).with_name('mercury_oracle.cpp').read_text())
    report=check_grid(folder,paths,(100,125),heights(kit),source,summarize)
    results=report['results']
    for system in ('linux','windows'):
        a,b=(results[mode+'_'+system]['standard'] for mode in ('old','new'))
        require(a['positions']==b['positions'],'Unexpected change on steep rays')
    return report


if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__)
    names=['old_linux','new_linux','old_windows','new_windows']
    for item in ('kit','destination',*names):p.add_argument(item,type=Path)
    args=p.parse_args()
    result=compute(args.kit,args.destination.resolve(),{name:getattr(args,name)for name in names})
    (args.destination/'result.json').write_text(json.dumps(result,indent=1,allow_nan=False)+'\n')
    for key,entry in result['results'].items():print(key,entry['positions'],entry['max_m'],entry['over_1mm'])
