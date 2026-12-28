"""Native Python binding and GeoTIFF round trip on a single real Apollo 15 tile."""
import base64,hashlib,json,math,subprocess
from importlib import metadata
from pathlib import Path

IMAGE='samples/upstream/photomet/cropped.cub'
SOURCE='f7288875e4c23999467cc19493104779ac8906b141a28616b6669f9fc44ad6ff'
TILE='afed27d6863fc5f04f8716db7c2cc0736daddb0e01763ed2a37ade0ae095f3ea'
MISSION=dict(SpacecraftName='APOLLO 15',InstrumentId='METRIC',TargetName='MOON',
             StartTime='1971-08-01T15:20:21.786')
VERSIONS=dict(astroset='10.0.0',isiscore='10.0.0')

def sha(data):return hashlib.sha256(data).hexdigest()

def original(root):
    # Exactly one little-endian, single-band Real tile at ISIS StartByte=65537.
    # Verify the whole file before using its raw DN bytes as an independent check.
    data=(root/IMAGE).read_bytes()
    if sha(data)!=SOURCE or sha(data[65536:105536])!=TILE:
        raise ValueError('Different Apollo 15 source or tile')
    return data

def check_install(root):
    result={}
    folder=root/'lib/python3.14/site-packages'
    for name,version in VERSIONS.items():
        info=metadata.distribution(name)
        expected=folder/name/('_'+name+'.pyd')
        rows=list(info.files or [])
        if info.version!=version or sum(row.locate()==expected for row in rows)!=1:
            raise ValueError('Wrong native binding '+name)
        for item in rows:
            if item.name=='RECORD':continue
            if not item.locate().is_relative_to(folder):
                raise ValueError('File outside installed Python distribution')
            data=item.read_binary()
            digest=base64.urlsafe_b64encode(hashlib.sha256(data).digest()).decode('ascii').rstrip('=')
            if len(data)!=item.size or item.hash.mode!='sha256' or item.hash.value!=digest:
                raise ValueError('Different installed file '+str(item))
        result[name]=info.version
    return result

def observation(body):
    obj=body['Root']['IsisCube']
    dims=obj['Core']['Dimensions']
    if [int(dims[k])for k in ('Samples','Lines','Bands')]!=[100,100,1]:
        raise ValueError('Wrong camera image size')
    info={k:obj['Instrument'][k]for k in MISSION}
    if info!=MISSION:raise ValueError('Changed camera label '+str(info))
    return info

def read_label(api,path):
    obj=api.Pvl()
    obj.readGdal(str(path))
    return observation(obj.toJson())

def check_apis(api,astroset,root,image):
    import sys
    label=api.Pvl()
    label.read(str(image))
    obj=label.toJson()
    observation(obj)
    # Real PVL -> ordered Python dictionaries -> native PVL. Compare every
    # field in order, then separately exercise UTF-8 filename I/O.
    reconstructed=api.Pvl()
    reconstructed.readObject(reconstructed,obj['Root'])
    same=json.dumps(reconstructed.toJson())==json.dumps(obj)
    other=Path('相机 标签.pvl')
    label.write(str(other))
    restored=api.Pvl()
    restored.read(str(other))
    if not same or restored.toJson()!=obj:raise ValueError('Ordered PVL round trip')
    keyword=api.PvlKeyword('像元大小Ω🌙')
    scale={'value':'月面Ω🌙','unit':'米'}
    keyword.setJsonValue(scale)
    if keyword.name()!='像元大小Ω🌙' or keyword.toJson()!=scale or keyword.unit()!='米':
        raise ValueError('Truncated Unicode keyword or unit')
    for val,exc in [({'x':{2}},TypeError),({'x':float('inf')},ValueError)]:
        try:keyword.setJsonValue(val)
        except exc:continue
        raise ValueError('Invalid JSON accepted')
    text='测试样例Ω🌙'
    xml=str(root/'bin/xml/getkey.xml')
    args=['from='+str(image),'keyword='+text]
    ui=astroset.UserInterfaceFromList(xml,args)
    if ui.GetString('KEYWORD')!=text or Path(ui.GetCubeName('FROM')).name!=image.name:
        raise ValueError('Damaged Qt argument')
    # Repeat and verify no borrowed input strings are retained after the call.
    before=sys.getrefcount(args[1])
    for i in range(3):
        more=astroset.UserInterfaceFromList(xml,args)
        if more.GetString('KEYWORD')!=text:raise ValueError('Changed repeated parameter')
        del more
    if sys.getrefcount(args[1])!=before:raise ValueError('Retained argument reference')
    try:astroset.UserInterfaceFromList(xml,[args[0],None])
    except (ValueError,TypeError):pass
    else:raise ValueError('Accepted a non-string argument')
    missing='缺少的图像.cub'
    try:api.Pvl().read(missing)
    except RuntimeError as exc:
        if missing not in str(exc):raise ValueError('Missing non-ASCII filename in exception')
    else:raise ValueError('Unexpected PVL read')
    return dict(ordered=True,saved=True,unicode=True,invalid_json=2,invalid_argument=True,
                released_arguments=True,missing_name=True)

def spatial(api):
    from osgeo import gdal,osr
    ref=osr.SpatialReference()
    if ref.ImportFromProj4('+proj=eqc +lat_ts=0 +lat_0=0 +lon_0=0 +R=3396190 +units=m +no_defs'):
        raise ValueError('Cannot construct Mars reference system')
    for name,step in [('火星地图.tif',100),('分辨率不符.tif',80)]:
        ds=gdal.GetDriverByName('GTiff').Create(name,4,3,1,gdal.GDT_Float32)
        ds.GetRasterBand(1).Fill(3)
        ds.SetGeoTransform([-200,100,0,300,0,-step])
        ds.SetProjection(ref.ExportToWkt())
        ds=None
        obj=api.Pvl()
        try:obj.readGdal(name)
        except RuntimeError as ex:
            if step==100 or 'resolution do not match' not in str(ex):raise
        else:
            if step!=100:raise ValueError('Accepted invalid resolution')
            mapping=obj.toJson()['Root']['IsisCube']['Mapping']
            if (mapping['ProjectionName']!='IProj' or
                [float(mapping[k]['value']) for k in ('EquatorialRadius','PolarRadius','PixelResolution')]!=[3396190,3396190,100] or
                [float(mapping[k])for k in ('UpperLeftCornerX','UpperLeftCornerY')]!=[-200,300] or
                not math.isclose(float(mapping['Scale']['value']),math.pi*3396190/18000,rel_tol=1e-12)):
                raise ValueError('GDAL projected coordinates or scale')
        # A dataset left open on the error path can prevent removal on Windows.
        Path(name).unlink()
    return dict(radius=3396190,pixel_metres=100,origin=[-200,300],invalid_resolution=True)

def validate(result):
    expected=dict(versions=VERSIONS,observation=MISSION,source=SOURCE,
        api=dict(ordered=True,saved=True,unicode=True,invalid_json=2,invalid_argument=True,
            released_arguments=True,missing_name=True),
        formats=['ISIS3','GTiff','ISIS3'],rasters=[TILE]*3,samples=10000,
        projected=dict(radius=3396190,pixel_metres=100,origin=[-200,300],invalid_resolution=True))
    if result!=expected:raise ValueError('Incomplete native Python and GeoTIFF measurements')

def run(root):
    # Deliberately call the C++ GDAL reader before importing osgeo. A native
    # script should also work when no other library registered GDAL drivers.
    from isiscore import isiscore as api
    image=Path('阿波罗 15.cub')
    image.write_bytes(original(root))
    obs=read_label(api,image)
    import astroset
    versions=check_install(root)
    checks=check_apis(api,astroset,root,image)
    from osgeo import gdal
    gdal.UseExceptions()
    tiff=Path('月面.tif')
    cube=Path('读回.cub')
    for src,dest in [(image,str(tiff)+'+gtiff'),(tiff,str(cube)+'+tile')]:
        cmd=[str(root/'bin/cubeatt.exe'),'from='+str(src),'to='+dest]
        proc=subprocess.run(cmd,stdin=subprocess.DEVNULL,stdout=subprocess.PIPE,stderr=subprocess.STDOUT,timeout=400)
        if proc.returncode:raise ValueError(('cubeatt',proc.returncode,proc.stdout[-430:]))
    rasters=[]
    formats=[]
    for path in (image,tiff,cube):
        ds=gdal.Open(str(path))
        if ((ds.RasterXSize,ds.RasterYSize,ds.RasterCount)!=(100,100,1) or
            ds.GetRasterBand(1).DataType!=gdal.GDT_Float32):
            raise ValueError('Different GDAL raster layout')
        formats.append(ds.GetDriver().ShortName)
        rasters.append(sha(ds.ReadRaster()))
        ds=None
        if read_label(api,path)!=obs:raise ValueError('Changed mission label')
    result=dict(versions=versions,observation=obs,source=sha(image.read_bytes()),api=checks,
                formats=formats,rasters=rasters,samples=10000,projected=spatial(api))
    validate(result)
    return result
