"""Portable science checks for an unmodified Linux reference and native Windows outputs."""
import collections,math,re,os,hashlib,json
from pathlib import Path
import numpy as np
from osgeo import gdal
from tracking import is_tracking,Tracking
gdal.UseExceptions()

number=r'[-+]?(?:\d+\.?\d*|\.\d+)(?:[Ee][-+]?\d+)?'
kv=re.compile(r'^\s*([a-z_]\w*)\s*=\s*('+number+r')(?:\s|$|<)',re.I|re.M)
drop={'startbyte','bytes','time','connecttime','executiontime','cputime','cpu','processid','runtime','systemtime','wallclock','buffersize','id','version','isistime','elapsed_time','totalelapsedtime','elapsedtime'}
def scalars(text):
    out={}
    counts=collections.Counter()
    for m in kv.finditer(text):
        k=m[1].lower()
        if k in drop:continue
        idx=counts[k]
        counts[k]+=1
        if idx>=6 or len(out)>240:continue
        v=float(m[2])
        if math.isfinite(v):out[k if not idx else k+'/'+str(idx)]=v
    return out
def measurements(text):
    # Capture scalar science values and the selected kernel/shape identities.
    # Exclude compiler source-line metadata from diagnostic PVL, while
    # retaining every image Line and Sample in ground point reports.
    science=re.sub(r'(?im)(^\s*File\s*=\s*[^\r\n]+\.(?:cpp|h|c)\s*\n)\s*Line\s*=\s*\d+\s*$',r'\1',text)
    metrics=scalars(science)
    labels={}
    data=re.sub(r'-\r?\n\s*','',text)
    for k in ('ShapeModel','InstrumentPositionQuality','InstrumentPointingQuality','TargetName',
              'SpacecraftName','InstrumentId','CameraVersion','Source','ProjectionName'):
        m=re.search(r'^\s*'+k+r'\s*=\s*([^\r\n]+)',data,flags=re.M|re.I)
        if not m:continue
        v=m[1].strip().strip('"')
        if k=='ShapeModel':v=v.replace('\\','/').split('/')[-1]
        if len(v)<160:labels[k]=v
    result={}
    if metrics:result['numbers']=metrics
    if labels:result['labels']=labels
    return result

def raster(path):
    if is_tracking(path):return Tracking(path).raster()
    # A bounded grid per band plus full statistics for small outputs. All DN
    # values are read through the corresponding platform's native GDAL.
    gdal.PushErrorHandler('CPLQuietErrorHandler')
    try:
        ds=gdal.Open(str(path),gdal.GA_ReadOnly)
        if ds is None or not ds.RasterCount:return None
        nx,ny,nb=ds.RasterXSize,ds.RasterYSize,ds.RasterCount
        if not (0<nx<10000000 and 0<ny<10000000):return None
        ret={'shape':[nx,ny,nb],'bands':{}}
        for idx in sorted(set([1,(nb+1)//2,nb])):
            band=ds.GetRasterBand(idx)
            if nx*ny<=3000000: a=band.ReadAsArray()
            else:a=band.ReadAsArray(buf_xsize=min(nx,96),buf_ysize=min(ny,96))
            a=np.asarray(a,dtype='float64')
            nodata=band.GetNoDataValue()
            ok=np.isfinite(a)&(np.abs(a)<1e30)
            if nodata is not None:ok &= (a!=nodata)
            good=a[ok]
            features={'count':int(good.size),'grid':list(a.shape),'type':int(band.DataType)}
            if len(good):
                features['stats']=[float(good.min()),float(good.max()),float(good.mean()),float(good.std())]
                ix=np.flatnonzero(ok)
                pos=ix[np.linspace(0,len(ix)-1,num=min(len(ix),17),dtype=int)]
                features['points']={str(int(i)):float(a.flat[i]) for i in pos}
            ret['bands'][str(idx)]=features
        if ds.GetGeoTransform(can_return_null=True) is not None:ret['geotransform']=list(ds.GetGeoTransform())
        ds=None
        return ret
    except (RuntimeError,ValueError,OverflowError,TypeError):return None
    finally:gdal.PopErrorHandler()

def inspect_file(path):
    result={'written':path.stat().st_size>0}
    ext=path.suffix.lower()
    if ext in {'.cub','.tiff','.tif','.img','.jpg','.jpeg','.png','.jp2','.fits','.fit','.qub','.bmp','.gif'}:
        info=raster(path)
        if info:result['raster']=info
    if ext in {'.pvl','.txt','.par','.log','.csv','.map','.def','.lab','.db','.lbl','.json'}:
        with path.open('rb') as f:content=f.read(200000).decode('utf-8','replace')
        result.update(measurements(content))
        if ext=='.csv':
            rows=[r for r in content.splitlines() if r.strip()]
            if len(rows)<4000 and path.stat().st_size<200000:
                result['rows']=len(rows)
                vals={}
                for r,line in enumerate(rows[:5]):
                    for i,v in enumerate(line.split(',')[:60]):
                        if re.fullmatch(number,v.strip()) and math.isfinite(float(v)):vals[f'{r}/{i}']=float(v)
                if vals:result['csv']=vals
    if ext in {'.cub','.bc','.bsp','.bds','.net','.raw','.dat'}:
        with path.open('rb') as f:head=f.read(16000)
        if head.startswith((b'DAF/',b'DAS/')):result['format']=head[:8].decode('ascii',errors='replace')
        if ext=='.cub':
            meta=measurements(head.split(b'End_Object\nEnd')[0].split(b'\0')[0].decode('utf8','replace'))
            if 'labels' in meta:result['labels']=meta['labels']
        if ext=='.raw':result['size']=path.stat().st_size
        if ext in ('.bc','.bsp') and head.startswith(b'DAF/'):
            from kernel_products import inspect_kernel
            result['kernel']=inspect_kernel(path)
    if len(result)==1:
        from products import content
        result['content']=content(path)
    return result

def snapshot(folder,stdout,paths):
    files={}
    for name in sorted(set(paths)):
        p=folder/name
        if p.is_file():files[name]=inspect_file(p)
    return {'files':files,'stdout':measurements(stdout)}


from comparison import compare

def radiometry(path):
    """Validate every band's DN interpretation, including unsampled bands.
    Preserve unset values separately from explicit GDAL unit scales and offsets.
    """
    if is_tracking(path):return Tracking(path).radiometry()
    def number(value):
        if value is None:return None
        if math.isnan(value):return 'NaN'
        if math.isinf(value):return 'Infinity' if value>0 else '-Infinity'
        return value
    ds=gdal.Open(str(path),gdal.GA_ReadOnly)
    groups=[]
    for k in range(1,ds.RasterCount+1):
        band=ds.GetRasterBand(k)
        profile=dict(type=int(band.DataType),scale=number(band.GetScale()),offset=number(band.GetOffset()),
                     nodata=number(band.GetNoDataValue()),unit=band.GetUnitType())
        if groups and groups[-1]['profile']==profile:groups[-1]['end']=k
        else:groups.append({'end':k,'profile':profile})
    if not groups:raise ValueError('Missing band calibration')
    result={'bands':groups}
    crs=ds.GetSpatialRef()
    if crs is not None and (crs.IsProjected() or crs.IsGeographic()):
        result['projection']=crs.GetAttrValue('PROJECTION') if crs.IsProjected() else 'geographic'
        result['axes']=[number(crs.GetSemiMajor()),number(crs.GetSemiMinor())]
        if crs.IsProjected():result['metres_per_unit']=number(crs.GetLinearUnits())
    band=ds=None
    return result
