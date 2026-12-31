"""Prepare the separate CaSSIS comparison after terrain_kit on the build host.
Four retained framelets, two independent Linux products per channel. This
supplement does not change the 2050 test IDs or their release fingerprint.
"""
import json,shutil,sys
from pathlib import Path
from layout import a,repo
sys.path.insert(0,str(a/'tests'))
from package_identity import filehash
from science_stage import dump
from osgeo import gdal
import pixels

def prepare(kit,framelets,default,stable):
    if not kit.is_relative_to(repo/'dist') or kit.name!='ISIS-Full-Test':
        raise ValueError('Use the local distribution')
    gdal.UseExceptions()
    dest=kit/'validation/cassis-pixels'
    dest.mkdir(exist_ok=True)
    for name in ('CaSSIS-Compare.cmd','cassis_pixels.py'):
        shutil.copyfile(a/'launchers/round7'/name,dest/name)
    meta=json.loads((kit/'release.json').read_bytes())
    ref={'release':meta['id'],'tests':{}}
    for ch in ('pan','red','blu','nir'):
        for mode,folder in [('default',default),('extended',stable)]:
            path=folder/(ch+'_equi.cub')
            ds=gdal.Open(str(path))
            grid=[ds.RasterXSize,ds.RasterYSize,*ds.GetGeoTransform()]
            ds=None
            ref['tests'][mode+'-'+ch]=dict(grid=grid,pixels=pixels.freeze(path,dest/'pixels'))
        name=ch+'framelet.cub'
        shutil.copyfile(framelets/name,dest/name)
    shutil.copyfile(framelets/'equi.map',dest/'equi.map')
    ref['files']={p.relative_to(kit).as_posix():filehash(p) for p in sorted(dest.rglob('*'))
                  if p.is_file() and p.name!='case.json'}
    for f in ('bin/cam2map.exe','bin/isis.dll','tests/pixels.py','tests/run_suite.py','tests/driver.py','tests/terrain-ids.txt'):
        ref['files'][f]=filehash(kit/f)
    dump(dest/'case.json',ref)
    meta['cassis_extra_sha256']=filehash(dest/'case.json')
    dump(kit/'release.json',meta)
    shutil.copyfile(a/'launchers/round7/Run-Review-13-root.cmd',kit.parent/'Run-Review-13.cmd')
    print(len(ref['tests']),len(ref['files']),meta['cassis_extra_sha256'])

if __name__=='__main__':
    prepare(*(Path(v).resolve() for v in sys.argv[1:]))
