"""Cross-check the oblique Apollo 15 metric-camera sample on raw LOLA heights.

Run on Linux after recording one ray per image pixel from each implementation.
Only this scene and its known projection are accepted. Distances are in metres.
"""
from pathlib import Path
import argparse,hashlib,json,math,sys
import numpy as np
from osgeo import gdal
from visibility_audit import digest,require

def adapt(source):
    # Use the same cell-gradient bound and subdivision search as for MDIS,
    # with the LOLA layout, global range and minimum angular radius.
    changes=[
        ('nx==23042&&ny==11522&&step>665&&step<666&&midlon==180&&radius==2439400&&offset==2439400&&scale==1&&high==2443897,"MDIS metadata"',
         'nx==1408&&ny==768&&step>236&&step<237&&midlon==180&&radius==1737400&&offset==1737400&&scale==.5&&high==1748167,"LOLA metadata"'),
        ('q>=-5382&&q<=4497','q>=-18252&&q<=21534'),
        ('rmin>2e6L','rmin>1.7e6L'),('2434017.99L','1728273.99L')]
    for old,new in changes:
        require(source.count(old)==1,'Review the ray solver before using the LOLA adaptation')
        source=source.replace(old,new)
    return source

def heights(kit):
    name='data/base/dems/ldem_128ppd_Mar2011_clon180_radius_pad.cub'
    index=json.loads((kit/'validation/science-data.json').read_bytes())
    dem=kit/name
    require(digest(dem)==index[name][1],'Different LOLA model')
    gdal.UseExceptions()
    ds=gdal.Open(str(dem))
    x0,dx,rx,y0,ry,dy=ds.GetGeoTransform()
    band,s=ds.GetRasterBand(1),ds.GetSpatialRef()
    radius=s.GetSemiMajor()
    require(radius==1737400 and rx==ry==0 and dx==-dy and band.GetOffset()==radius and
            band.GetScale()==.5 and (ds.RasterXSize,ds.RasterYSize)==(46082,23042),'Unexpected LOLA map')
    # The oracle rejects any ray requiring extrapolation past these posts.
    west=int((math.radians(51-180)*radius-x0)/dx)
    north=int((y0-math.radians(17)*radius)/dx)
    nx,ny=128*11,128*6
    header=[nx,ny,x0+west*dx,y0-north*dx,dx,band.GetOffset(),band.GetScale(),radius,
            s.GetProjParm('central_meridian'),1748167]
    ary=band.ReadAsArray(west,north,nx,ny)
    require(ary.dtype==np.dtype('<i2'),'Unexpected LOLA storage')
    dataset=(' '.join(map(str,header))+'\n').encode('ascii')+ary.tobytes()
    return dataset,dict(name=name,sha256=index[name][1],header=header,window=[west,north,nx,ny],
                        values=hashlib.sha256(dataset).hexdigest())

def summarize(label,rays,delta,entry):
    for incr,app in ((21,'camstats'),(25,'caminfo')):
        axis=list(range(0,99,incr))+[99]
        sub=np.array([y*100+x for y in axis for x in axis])
        vals=rays[sub,13].astype(np.longdouble)
        entry[app]=dict(count=len(vals),max_m=float(delta[sub].max()),increment=incr,
                        minimum=float(vals.min()),maximum=float(vals.max()),average=float(vals.mean()),
                        standarddeviation=float(vals.std(ddof=1)))
    if label.startswith('new_'):
        require(entry['max_m']<1.e-5,'Incorrect oblique ray')


def compute(kit,folder,paths):
    from orbital_grid import check_grid
    source=adapt(Path(__file__).with_name('mercury_oracle.cpp').read_text())
    return check_grid(folder,paths,(100,100),heights(kit),source,summarize)

def validate_workflows(summary,plan,records,linux):
    """Compare both reports at the original tolerances and supplement the oblique fields."""
    sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'tests'))
    from comparison import compare
    cases={v['id']:v for v in plan['cases']}
    evidence={}
    for app in ('camstats','caminfo'):
        key='S-Apollo15-'+app
        case=cases[key]
        row=records[key]
        ref=linux[key]
        require(row['status'] in ('PASS','REVIEW') and ref['id']==key and ref['status'] in ('PASS','REVIEW')
                and all([s['tool'] for s in rec['steps']]==['spiceinit',app] and
                        all(s['exit']==0 for s in rec['steps']) for rec in (row,ref)),
                'Unexpected Apollo 15 workflow')
        count,diffs=compare(ref['observed'],row['observed'])
        require(count and not diffs,'Changed corrected reference')
        result={'corrected_checks':count,'original':row['status'],'oracle':{}}
        for name,source in (('old_linux',case['reference']),('new_linux',ref['observed']),('new_windows',row['observed'])):
            values=source['files']['report.pvl']['numbers']
            points=summary['results'][name][app]
            errs=[]
            for field in ('minimum','maximum','average','standarddeviation'):
                for prefix in ('obliquesampleresolution','obliquelineresolution','obliqueresolution'):
                    for suffix in ('','/1'):
                        name_key=prefix+field+suffix
                        if name_key in values:errs.append(abs(values[name_key]-points[field]))
            require(len(errs)==(14 if app=='caminfo' else 12) and max(errs)<1.e-8,
                    'Unexpected resolution statistics')
            result['oracle'][name]=dict(fields=len(errs),max_abs_m_per_px=max(errs))
        evidence[key]=result
    return evidence

if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__)
    names=['old_linux','new_linux','old_windows','new_windows']
    for item in ('kit','destination',*names):p.add_argument(item,type=Path)
    args=p.parse_args()
    result=compute(args.kit,args.destination.resolve(),{name:getattr(args,name)for name in names})
    (args.destination/'result.json').write_text(json.dumps(result,indent=1,allow_nan=False)+'\n')
    for key,entry in result['results'].items():print(key,entry['positions'],entry['max_m'],entry['over_1mm'])
