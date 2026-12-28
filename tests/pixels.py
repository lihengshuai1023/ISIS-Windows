"""Lossless reference streams, native GDAL data in band/line/sample order.
Fast path checks all bytes without reading data again from USB. For a mismatch
load the corresponding compressed Linux reference, one stripe at a time.
"""
from pathlib import Path
import os,gzip,hashlib,math,re,tempfile
import numpy as np
from osgeo import gdal

def stream(path):
    from tracking import is_tracking,Tracking
    if is_tracking(path):
        yield from Tracking(path).blocks()
        return
    ds=gdal.Open(str(path),gdal.GA_ReadOnly)
    nx,ny,nb=ds.RasterXSize,ds.RasterYSize,ds.RasterCount
    for k in range(1,nb+1):
        band=ds.GetRasterBand(k)
        lines=max(1,2**20//nx)
        for row in range(0,ny,lines):
            block=band.ReadAsArray(0,row,nx,min(lines,ny-row))
            if block is None or block.shape!=(min(lines,ny-row),nx):raise OSError('Invalid block returned by GDAL')
            if block.dtype.kind not in 'uif':raise ValueError(str(block.dtype))
            yield k,row,np.ascontiguousarray(block,dtype=block.dtype.newbyteorder('<'))
    ds=None

def scan(path,out=None):
    digest=hashlib.sha256()
    samples=0
    types=[]
    for k,row,block in stream(path):
        raw=memoryview(block).cast('B')
        if not row:types.append(block.dtype.str)
        digest.update(raw)
        if out is not None:out.write(raw)
        samples+=block.size
    return dict(sha256=digest.hexdigest(),samples=samples,types=types)

def blob(folder,tag):
    if not re.fullmatch('[a-f0-9]{64}',tag):raise ValueError('Bad raster key')
    return folder/tag[:2]/(tag+'.gz')

def freeze(path,folder):
    folder.mkdir(parents=True,exist_ok=True)
    with tempfile.NamedTemporaryFile(dir=folder,delete=False) as f:
        temp=Path(f.name)
        with gzip.GzipFile(filename='',mode='wb',fileobj=f,compresslevel=1,mtime=0) as zipped:
            info=scan(path,zipped)
    dest=blob(folder,info['sha256'])
    dest.parent.mkdir(parents=True,exist_ok=True)
    if dest.exists():
        temp.unlink()
    else:os.replace(temp,dest)
    return info

def check(path,folder,ref,mapping=None):
    actual=scan(path)
    if actual==ref:return dict(**actual,status='EXACT',different=0,over=0)
    if actual['samples']!=ref['samples'] or actual['types']!=ref['types']:
        return dict(**actual,status='FORMAT',different=None,over=None)
    sha=hashlib.sha256()
    special=changed=outside=0
    maximum=0.0
    first=None
    with gzip.open(blob(folder,ref['sha256']),'rb') as zipped:
        for k,start,block in stream(path):
            buf=zipped.read(block.nbytes)
            if len(buf)!=block.nbytes:raise OSError('Incomplete reference image')
            sha.update(buf)
            original=np.frombuffer(buf,dtype=block.dtype).reshape(block.shape)
            eq=original==block
            if block.dtype.kind=='f':eq|=np.isnan(block)&np.isnan(original)
            n=block.size-int(np.count_nonzero(eq))
            if not n:continue
            changed+=n
            a=original[~eq].astype('float64')
            b=block[~eq].astype('float64')
            invalid=~np.isfinite(a)|~np.isfinite(b)|(np.abs(a)>1e30)|(np.abs(b)>1e30)
            if mapping and block.dtype==np.dtype('<i2'):
                invalid|=(a<-32752)|(b<-32752)
            special+=int(np.count_nonzero(invalid))
            # Different special values must never pass a relative tolerance.
            diff=np.abs(a-b)
            usable=diff[~invalid]
            if usable.size:maximum=max(maximum,float(usable.max()))
            bad=invalid|(diff>np.maximum(2e-6,2e-6*np.maximum(np.abs(a),np.abs(b))))
            if block.dtype.kind in 'ui':bad[:]=True
            outside+=int(np.count_nonzero(bad))
            if first is None and np.any(bad):
                i=int(np.argmax(bad))
                y,x=divmod(int(np.flatnonzero(~eq)[i]),block.shape[1])
                first=dict(band=k,line=start+y+1,sample=x+1,expected=str(a[i]),got=str(b[i]))
        if zipped.read(1) or sha.hexdigest()!=ref['sha256']:raise OSError('Bad reference raster checksum')
    data=dict(**actual,status='DIFFERENT' if outside else 'CLOSE',different=changed,
                over=outside,special=special,max_abs=maximum,first=first)
    if mapping:
        # Supplementary physical DN error. Never override the strict integer verdict.
        data.update(encoding=mapping,max_dn_error=abs(mapping['scale'])*maximum)
    return data

def extent_difference(path,folder,ref,expected,measured):
    """Retain FORMAT. For a shorter one-band grid with an identical origin,
    also compare all common pixels byte-for-byte and count reference nulls.
    Never align on content or infer a georeference from the image size.
    """
    verdict=dict(status='FORMAT',samples=0)
    base=expected['raster']
    target=measured.get('raster',{})
    shape=target.get('shape',[])
    nx,ny,bands=base['shape']
    if (len(shape)!=3 or not base.get('geotransform') or base['geotransform']!=target.get('geotransform')
        or shape[0]!=nx or shape[2]!=bands or bands!=1 or not 0<shape[1]<ny
        or expected.get('radiometry')!=measured.get('radiometry')
        or ref['types'] not in (['<u4'],['<f4'])):return verdict
    dtype=np.dtype(ref['types'][0])
    code=0 if dtype.kind=='u' else 0xff7ffffb
    original=hashlib.sha256()
    current=hashlib.sha256()
    rows=changed=nulls=0
    with gzip.open(blob(folder,ref['sha256']),'rb')as src:
        for band,start,block in stream(path):
            if block.dtype!=dtype or band!=1 or block.shape[1]!=nx or start!=rows:return verdict
            read=src.read(block.nbytes)
            if len(read)!=block.nbytes:raise ValueError('Truncated reference image')
            original.update(read)
            current.update(memoryview(block).cast('B'))
            changed+=int(np.count_nonzero(np.frombuffer(read,dtype='<u4').reshape(block.shape)!=block.view('<u4')))
            rows+=block.shape[0]
        if rows!=shape[1]:raise ValueError('Incomplete common image')
        prefix=original.hexdigest()
        length=nx*(ny-rows)*4
        while length:
            read=src.read(min(2**20,length))
            if not read or len(read)%4:raise ValueError('Truncated image border')
            original.update(read)
            length-=len(read)
            nulls+=int(np.count_nonzero(np.frombuffer(read,dtype='<u4')==code))
        if src.read(1) or original.hexdigest()!=ref['sha256']:raise ValueError('Wrong reference image')
    common=nx*rows
    return dict(status='FORMAT',types=ref['types'],sha256=current.hexdigest(),samples=common,
                common_grid=dict(width=nx,lines=rows,reference_lines=ny,reference_prefix_sha256=prefix,
                                 raw_differences=changed,trailing_pixels=nx*(ny-rows),trailing_nulls=nulls))
