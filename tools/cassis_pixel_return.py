"""Verify retained four-channel images with trusted local references, never USB code."""
import json,re
from pathlib import Path
import sys
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"tests"))
from package_identity import filehash

def read(kit,folder,deep=False):
    where=kit/'validation/cassis-pixels'
    ref=json.loads((where/'case.json').read_bytes())
    tag=json.loads((kit/'release.json').read_bytes())['cassis_extra_sha256']
    data=folder/'summary.json'
    if data.is_symlink() or data.stat().st_size>1024*1024:raise ValueError('Bad CaSSIS summary')
    info=json.loads(data.read_bytes())
    if (info['release']!=ref['release'] or filehash(where/'case.json')!=tag or
        info['case_sha256']!=tag or info['id']!=folder.name or set(info['rows'])!=set(ref['tests'])):
        raise ValueError('CaSSIS build, batch or image inventory mismatch')
    if deep:
        from osgeo import gdal
        import pixels
        gdal.UseExceptions()
        gdal.SetConfigOption('GDAL_PAM_ENABLED','NO')
    summary={m:dict(over=0,different=0,samples=0,maximum=0.0) for m in ('default','extended')}
    for key,expected in ref['tests'].items():
        image=folder/(key+'.cub')
        row=info['rows'][key]
        if (image.is_symlink() or image.stat().st_size>20*2**20 or filehash(image)!=row['cube']
            or row.get('status') not in ('EXACT','CLOSE','DIFFERENT') or row.get('grid')!=expected['grid']
            or row['samples']!=expected['pixels']['samples'] or not 0<=row['over']<=row['different']<=row['samples']):
            raise ValueError('Missing or damaged '+key)
        if deep:
            ds=gdal.Open(str(image))
            if [ds.RasterXSize,ds.RasterYSize,*ds.GetGeoTransform()]!=expected['grid']:
                raise ValueError('Changed image coordinates '+key)
            ds=None
            actual=pixels.check(image,where/'pixels',expected['pixels'])
            if any(row.get(k)!=v for k,v in actual.items() if k!='first'):
                raise ValueError('Pixel comparison mismatch '+key)
        group=summary[key.split('-')[0]]
        for field in ('samples','over','different'):group[field]+=row[field]
        group['maximum']=max(row.get('max_abs',0),group['maximum'])
    return dict(id=folder.name,results=summary,recalculated=deep)

if __name__=='__main__':
    import sys
    print(json.dumps(read(Path(sys.argv[1]),Path(sys.argv[2]),True),indent=1))
