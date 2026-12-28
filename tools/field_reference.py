"""Independent direct SPK control and full, unrounded ringspt CSV on Linux."""
from layout import *
import sys,tempfile,math
sys.path.insert(0,str(a/'tests'))
from package_identity import filehash
from products import content

dest=build/'field-reference.json'
ring='T-ringspt-imagePosition'
table='output/appendedOutput_tmp.txt'
kernels=['base/kernels/lsk/naif0012.tls','mro/kernels/pck/pck00010.tpc',
         'base/kernels/spk/de430.bsp','base/kernels/spk/mar097.bsp']

def profile(root,plan):
    from inventory import signature
    case=next(c for c in plan['cases'] if c['id']==ring)
    tol=root/case['inputs']['input/appendedOutput.txt.TOL'].replace('@samples@/','samples/')
    if filehash(tol)!=tol.name or float(tol.read_text())!=1.e-7:
        raise ValueError('Check ringspt file tolerance')
    return dict(kernels={name:filehash(root/'data'/name) for name in kernels},
                inputs=signature([case[k] for k in ('inputs','steps')]),source=filehash(Path(__file__)),
                executable=filehash(linux/'bin/ringspt'),library=filehash(linux/'lib/libisis.so'),
                text=case['reference']['files'][table]['content']['text_sha256'])

def attach(root,plan):
    result=json.loads(dest.read_bytes())
    if result['profile']!=profile(root,plan):raise ValueError('Stale field control')
    return result

def capture():
    from data import env
    from driver import process
    import spiceypy as spice
    plan=json.loads((out/'tests/plan.json').read_bytes())
    result={'profile':profile(out,plan),'ground_azimuth':True}
    case=next(c for c in plan['cases'] if c['id']==ring)
    base=env()
    base.update(ISIS_SAMPLES=str(out/'samples'),ISIS_VALIDATION_DB=str(out/'etc/SpiceQL/spiceqldb.hdf'),
                PROJ_DATA=str(linux/'share/proj'),GDAL_DATA=str(linux/'share/gdal'))
    with tempfile.TemporaryDirectory(dir=w/'scratch') as name:
        cwd=Path(name)
        row=process(case,cwd,base,case['reference'],save=build/'field-ringspt.log',
                    linux_replay=out/'validation/pixels')
        if row['status']!='PASS' or content(cwd/table)['text_sha256']!=result['profile']['text']:
            raise ValueError('Cannot regenerate the original Linux CSV')
        result['csv']=(cwd/table).read_text(encoding='utf8')
    # Evaluate directly from the ephemeris, not the two position cache
    # samples. The CTX centre time is the same for all three shape models.
    utc='2006-11-19T06:16:39.0215721'
    try:
        for filename in kernels:spice.furnsh(str(out/'data'/filename))
        et=spice.str2et(utc)
        posvel=spice.spkez(10,et,'J2000','LT+S',499)[0]
        pole=spice.pxform('J2000','IAU_MARS',et)[2]
        normal=spice.ucrss(posvel[:3],posvel[3:])
        x=spice.ucrss(pole,normal)
        y=spice.ucrss(normal,x)
        longitude=math.degrees(math.atan2(spice.vdot(y,posvel[:3]),spice.vdot(x,posvel[:3])))%360
        result['sun']=dict(utc=utc,et=et,longitude=longitude,velocity=list(posvel[3:]))
    finally:spice.kclear()
    dest.write_text(json.dumps(result,allow_nan=False,indent=1)+'\n')
    print(result['sun'],result['profile']['text'])

if __name__=='__main__':capture()
