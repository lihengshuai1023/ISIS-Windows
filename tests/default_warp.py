"""Four channels under the DLL default. Keep the 2050 primary verdicts independent."""
import json,os,subprocess,sys,traceback
from pathlib import Path
from package_identity import filehash

def verify(root,dest,release,deep=False):
    folder,=[p for p in dest.glob('CaSSIS-*') if p.is_dir()]
    if folder.is_symlink():raise ValueError('Unexpected CaSSIS link')
    summary=json.loads((folder/'summary.json').read_bytes())
    base=root/'validation/cassis-pixels'
    cases=base/'case.json'
    refs=json.loads(cases.read_bytes())
    meta=json.loads((root/'release.json').read_bytes())
    if not (filehash(cases)==summary['case_sha256']==meta['cassis_extra_sha256']
            and release==summary['release']==meta['id']==refs['release']
            and summary['id']==folder.name and summary['selection']=={'extended':'library-default'}
            and set(summary['rows'])=={'extended-'+c for c in ('pan','red','nir','blu')}):
        raise ValueError('Incomplete or mismatched default-mode evidence')
    total=changed=over=special=0
    for name,row in summary['rows'].items():
        image=folder/(name+'.cub')
        ref=refs['tests'][name]
        if (image.is_symlink() or row['cube']!=filehash(image) or row['grid']!=ref['grid']
            or row['samples']!=ref['pixels']['samples'] or row['types']!=ref['pixels']['types']):
            raise ValueError('Output mismatch '+name)
        if deep:
            from osgeo import gdal
            import pixels
            gdal.UseExceptions()
            gdal.SetConfigOption('GDAL_PAM_ENABLED','NO')
            ds=gdal.Open(str(image))
            if [ds.RasterXSize,ds.RasterYSize,*ds.GetGeoTransform()]!=row['grid']:
                raise ValueError('Grid differs '+name)
            ds=None
            result=pixels.check(image,base/'pixels',ref['pixels'])
            if result!={k:v for k,v in row.items() if k not in ('seconds','cube','grid')}:
                raise ValueError('Measurement differs '+name)
        if row['status'] not in ('CLOSE','EXACT','DIFFERENT'):raise ValueError('Invalid comparison '+name)
        total+=row['samples']
        changed+=row['different']
        over+=row['over']
        special+=row.get('special',0)
    return dict(status='MATCH' if not (over or special) else 'CHECK',folder=folder.name,
                samples=total,different=changed,over=over,special=special,summary=filehash(folder/'summary.json'))

def capture(root,dest,release):
    command=[sys.executable,'-I','-B','-X','utf8','-u',str(root/'validation/cassis-pixels/cassis_pixels.py'),
             str(dest),'--active-only']
    print('Saving four CaSSIS images with no interpolation override. This can take several minutes.',flush=True)
    env=os.environ.copy()
    env.pop('ISIS_STABLE_WARP',None)
    with (dest/'cassis-default.log').open('wb') as log:
        try:
            test=subprocess.run(command,cwd=root,env=env,stdout=log,stderr=subprocess.STDOUT,
                                stdin=subprocess.DEVNULL,timeout=7500)
            result=verify(root,dest,release)
            if test.returncode!=int(result['status']!='MATCH'):raise ValueError('Unexpected return code')
            return result
        except Exception:
            log.write(traceback.format_exc().encode('utf8'))
            return dict(status='CHECK',error='See cassis-default.log')

if __name__=='__main__':
    root,dest=(Path(v).resolve() for v in sys.argv[1:])
    run=json.loads((dest/'run.json').read_bytes())
    actual=verify(root,dest,run['release'],deep=True)
    if actual!=run.get('cassis_default'):raise ValueError('Run summary and returned images differ')
    print(json.dumps(actual))
