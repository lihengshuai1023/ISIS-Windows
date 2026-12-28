"""Export numerical investigations from diagnostic builds, separately from release tests."""
from layout import *
import hashlib,sys,shutil,zipfile,argparse,difflib
from osgeo import gdal
gdal.UseExceptions()
sys.path.insert(0,str(a/'tests'))
from pixels import scan
from package_identity import filehash
from moc_audit import audit
import appfix

def one(folder,test):
    match,=(w/'preflight'/folder).glob('*/artifacts/'+test)
    return match

def dump(info):
    result=json.dumps(info,ensure_ascii=False,allow_nan=False,indent=1)+'\n'
    if str(repo) in result or str(linux) in result:raise ValueError('Absolute path')
    return result

def collect(dest):
    controls=build/'demcomp'
    nop=build/'noprobe'
    base=src/'src/base/objs/DemShape/DemShape.cpp'
    standard=base.read_text()
    amended=appfix.apply(str(base),standard)
    if standard==amended:raise ValueError('Missing DemShape change')
    folders=dict(linux=nop,original2=controls/'original2',original3=controls/'original3',
                 fixed2=controls/'fixed2',fixed3=controls/'fixed3',
                 windows_wine=one('noptrace3','S-network-noproj'))
    rows={}
    hashes={}
    outfiles={}
    for k,d in folders.items():
        if d.parent==controls:
            code=(d/'linux.cpp').read_text()
            if code!=(amended if k.startswith('fixed') else standard):raise ValueError('Wrong variant '+k)
        trace=d/'nop.trace'
        cube=d/('camera.cub' if k=='windows_wine' else 'trace.cub')
        image=scan(cube)
        if image['samples']!=2880000 or trace.stat().st_size!=4028*12*8:raise ValueError('Incomplete noproj trace')
        if image['types']!=['<f4']:raise ValueError(image)
        rows[k]=dict(nop_sha256=filehash(trace),pixels_sha256=image['sha256'])
        outfiles['noproj/'+k+'.trace']=trace
        hashes[image['sha256']]=cube
    assert rows['original2']==rows['original3']==rows['linux']
    assert rows['fixed2']==rows['fixed3']==rows['windows_wine'] and rows['fixed2']!=rows['original2']
    trace1=build/'demtrace/dem.trace'
    trace2=one('demtrace1','S-network-noproj')/'dem.trace'
    assert trace1.stat().st_size==554686*16*8 and filehash(trace1)==filehash(trace2)
    outfiles['dem/shared.trace']=trace1
    for name in ('noprobe/cam2cam.cpp','noprobe/winnop.cpp','noprobe/noproj.cpp','camprobe/camtest.cpp',
                 'demtrace/linux.cpp','demtrace/DemShape.cpp','demcomp/fixed2/linux.cpp','demcomp/original2/linux.cpp'):
        outfiles['src/'+name]=build/name
    # Preserve camera traces with source and output pixel bytes. Full cube
    # headers contain machine-specific history and are deliberately excluded.
    dem=out/'data/base/dems/molaMarsPlanetaryRadius0005.cub'
    camera=dict(linux=build/'camprobe',before=one('camtrace1','S-network-camtest'),
                after=one('camtrace2','S-network-camtest'))
    measured=audit(dem,**camera)
    if measured!=json.loads((build/'diagnostics/moc/comparison.json').read_bytes()):
        raise ValueError('MOLA recalculation changed')
    for k,d in camera.items():
        outfiles['camtest/'+k+'.trace']=d/'camera.trace'
        hashes[measured[k]['camtest_pixel_sha256']]=d/('trace.cub' if k=='linux' else 'err.cub')
    angles=json.loads((w/'logs/baseangles35.log').read_bytes())
    assert not angles['fma'] and angles['values']==20980
    info=dict(scope='Instrumented development builds under Linux and Wine. These diagnostics are independent of any Windows acceptance run.',
        noproj=dict(rows=rows,samples=2880000,points=4028,record_format='12 little-endian binary64 values per point',
                    columns=['outSample','outLine','inSample','inLine','inputET','longitude','latitude','radius_m','x_km','y_km','z_km','outputET'],
                    source_sha256=filehash(base),input_sha256=filehash(out/'samples/network/cube1.cub'),
                    compiler_flags={'original2':'-O2','fixed2':'-O2','original3':'-O3','fixed3':'-O3'}),
        dem=dict(points=554686,linux_sha256=filehash(trace1),windows_wine_sha256=filehash(trace2),
                 record_format='16 little-endian binary64 values per point, identical traces stored once',
                 columns=['observer_x','observer_y','observer_z','look_x','look_y','look_z','t','x','y','z','radius_km',
                          'lat_deg','lon_deg','world_x','world_y','dem_radius_km']),
        camtest=measured,angles_baseline=angles,fit=json.loads((build/'fit-check.json').read_bytes()),
        lro={p.parent.name:json.loads(p.read_bytes()) for p in sorted((build/'geometry').glob('*/compare.json'))})
    dest.mkdir(exist_ok=True,parents=True)
    temp=dest/'camera-traces.zip.writing'
    with zipfile.ZipFile(temp,'w',compression=zipfile.ZIP_DEFLATED,compresslevel=2) as z:
        z.writestr('measurements.json',dump(info))
        z.writestr('src/dem-change.diff',''.join(difflib.unified_diff(standard.splitlines(True),amended.splitlines(True),
                                                                     'original/DemShape.cpp','fixed/DemShape.cpp')))
        for key,path in sorted(outfiles.items()):
            if path.suffix=='.cpp' and str(repo) in path.read_text():raise ValueError('Absolute source path')
            z.write(path,key)
        for sha,cube in sorted(hashes.items()):
            raw=gdal.Open(str(cube)).ReadAsArray().astype('<f4').tobytes()
            if hashlib.sha256(raw).hexdigest()!=sha:raise ValueError('Raw raster mismatch')
            z.writestr('pixels/'+sha+'.f32',raw)
    with zipfile.ZipFile(temp) as z:
        if z.testzip():raise ValueError('Compressed evidence is damaged')
        if json.loads(z.read('measurements.json'))!=info:raise ValueError('Lost metadata')
    archive=dest/'camera-traces.zip'
    temp.replace(archive)
    info['zip_sha256']=filehash(archive)
    (dest/'measurements.json').write_text(dump(info),encoding='utf8')
    print('Saved',archive.name,archive.stat().st_size,info['zip_sha256'],flush=True)

if __name__=='__main__':
    if not __debug__:raise RuntimeError('Enable assertions')
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('dest',type=Path)
    collect(p.parse_args().dest)
