"""Check the cropped mosaic's common raster and its trailing border independently."""
import hashlib,os,struct,shutil
from pathlib import Path

def measure(folder,env,log,limit):
    from osgeo import gdal
    from driver import run_process
    source=folder/'isis/src/base/unitTestData/ProcessMapMosaic'
    here=folder/'boundary'
    here.mkdir()
    files=['unitTest_crop.cub','unitTest_nocrop.cub']
    for f in files:shutil.copyfile(source/f,here/f)
    (here/'inputs.lis').write_bytes(('\n'.join(files)+'\n').encode('ascii'))
    program=Path(env['ISISROOT'])/'bin'/('automos.exe' if os.name=='nt' else 'automos')
    args=['fromlist=inputs.lis','mosaic=result.cub','matchbandbin=no','priority=ontop','grange=auto','track=no']
    run=run_process([str(program),*args],here,env,limit)
    with log.open('a',encoding='utf8',newline='\n') as output:
        output.write('\n--- Independent cropped mosaic and border check ---\n'+run['text'])
    if run['exit']!=0:raise ValueError('Cropped mosaic execution failed '+str(run['exit']))
    original=gdal.Open(str(here/files[-1]))
    width,height=original.RasterXSize,original.RasterYSize
    original=None
    result=gdal.Open(str(here/'result.cub'))
    band=result.GetRasterBand(1)
    if result.RasterXSize!=width or result.RasterCount!=1 or result.RasterYSize<height or band.DataType!=gdal.GDT_Float32:
        raise ValueError('Unexpected grid dimensions or type')
    extra=result.RasterYSize-height
    main=band.ReadRaster(0,0,width,height)
    edge=band.ReadRaster(0,height,width,extra) if extra else b''
    if len(main)!=4*width*height or len(edge)!=4*width*extra:raise ValueError('Incomplete grid')
    value=dict(geotransform=list(result.GetGeoTransform()),size=[width,result.RasterYSize],
               common=width*height,shared_sha256=hashlib.sha256(main).hexdigest(),border_count=width*extra,
               border_nulls=sum(v==0xff7ffffb for v, in struct.iter_unpack('<I',edge)),
               border_sha256=hashlib.sha256(edge).hexdigest())
    band=result=None
    return value

def match(linux,actual):
    # Check every float including special-pixel values, and all six map
    # coefficients. Never count a matching common grid as a size match.
    for row in (linux,actual):
        w,h=row['size']
        if (w<=0 or h<=0 or row['common']<=0 or row['common']%w or
            row['common']+row['border_count']!=w*h or row['border_count'] not in (0,w) or
            row['border_nulls']!=row['border_count'] or
            row['border_sha256']!=hashlib.sha256(struct.pack('<I',0xff7ffffb)*row['border_count']).hexdigest()):
            return False
    return (linux['size'][0]==actual['size'][0] and all(linux[n]==actual[n] for n in
            ('geotransform','common','shared_sha256')))
