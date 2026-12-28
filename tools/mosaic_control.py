"""Recreate the cropped-grid unit test via automos. Record all native pixels."""
import json,os,sys,subprocess,hashlib,shutil,tempfile,struct
from pathlib import Path
WIN=os.name=='nt'
ARGS=['fromlist=inputs.lis','mosaic=result.cub','matchbandbin=no','priority=ontop','grange=auto','track=no']
INPUTS=['isis/src/base/unitTestData/ProcessMapMosaic/unitTest_'+n+'.cub' for n in ('crop','nocrop')]
def get(path):return json.loads(path.read_bytes())
def tag(p):
    with p.open('rb') as f:return hashlib.file_digest(f,'sha256').hexdigest()

def probe(root,dest):
    sys.path.insert(0,str(root/'tests'))
    from run_suite import environment
    case=get(root/'validation/class-index.json')['cases']['ProcessMapMosaic']
    with tempfile.TemporaryDirectory(prefix='grid-',ignore_cleanup_errors=True) as t:
        work=Path(t)
        if WIN:
            env=environment(work,True)
            os.environ.update(env)
            handle=os.add_dll_directory(str(root/'bin'))
        else:
            env=dict(os.environ,HOME=work.as_posix(),TEMPORARY=work.as_posix(),
                     ISISDATA=(root/'data').as_posix(),SPICEQL_CACHE_DIR=(work/'cache').as_posix())
        from osgeo import gdal
        gdal.UseExceptions()
        files=[]
        raw=[]
        for name in INPUTS:
            meta=case['media'][name]
            file=work/Path(name).name
            shutil.copyfile(root/meta['path'],file)
            files.append(file.name)
            if tag(file)!=meta['sha256']:raise ValueError('Mosaic input changed')
            ds=gdal.Open(str(file))
            raw.append(dict(name=name,sha256=tag(file),size=[ds.RasterXSize,ds.RasterYSize],
                geotransform=list(ds.GetGeoTransform())))
            ds=None
        (work/'inputs.lis').write_bytes(('\n'.join(files)+'\n').encode('ascii'))
        program=Path(env['ISISROOT'])/'bin'/('automos.exe' if WIN else 'automos')
        lib=Path(env['ISISROOT'])/('bin/isis.dll' if WIN else 'lib/libisis.so')
        columns=raw[-1]['size'][0]
        rows=raw[-1]['size'][1]
        variants=['windows'] if WIN else ['stock','rounded']
        evidence={}
        for key in variants:
            tmp=work/key
            tmp.mkdir()
            options=dict(env)
            if key=='rounded':
                override=dest.parent/'reference-tools/dem/libgrid.so'
                options['LD_PRELOAD']=str(override)
            for n in files+['inputs.lis']:shutil.copyfile(work/n,tmp/n)
            subprocess.run([str(program),*ARGS],cwd=tmp,env=options,check=True,timeout=300)
            ds=gdal.Open(str(tmp/'result.cub'))
            band=ds.GetRasterBand(1)
            if (ds.RasterXSize!=columns or ds.RasterCount!=1 or ds.RasterYSize<rows or
                band.DataType!=gdal.GDT_Float32):raise ValueError('Unexpected mosaic output')
            shared=band.ReadRaster(0,0,columns,rows)
            extra=ds.RasterYSize-rows
            border=band.ReadRaster(0,rows,columns,extra) if extra else b''
            if len(shared)!=columns*rows*4 or len(border)!=columns*extra*4:raise ValueError('Incomplete output')
            evidence[key]=dict(inputs=raw,arguments=ARGS,exe=tag(program),library=tag(lib),
                    size=[columns,ds.RasterYSize],geotransform=list(ds.GetGeoTransform()),
                    common=rows*columns,shared_sha256=hashlib.sha256(shared).hexdigest(),
                    border_count=columns*extra,border_nulls=sum(n==0xff7ffffb for n, in struct.iter_unpack('<I',border)),
                    border_sha256=hashlib.sha256(border).hexdigest())
            if key=='rounded':evidence[key]['override']=tag(override)
            band=ds=None
    dest.write_text(json.dumps(evidence,indent=1)+'\n',encoding='utf8')
    print('Grids',[(k,v['size'],v['common'],v['border_nulls'],v['shared_sha256'][:16])for k,v in evidence.items()])

def audit(kit,folder):
    cases={**get(folder/'grid-linux.json'),**get(folder/'grid-windows.json')}
    stock=cases['stock']
    run=cases['windows']
    ledger=get(kit/'validation/linux-replay.json')['inputs']
    if (run['library']!=tag(kit/'bin/isis.dll') or run['exe']!=tag(kit/'bin/automos.exe') or
        stock['library']!=ledger['programs']['libisis.so'] or stock['exe']!=ledger['programs']['automos'] or
        cases['rounded']['override']!=ledger['alternate']['dem/libgrid.so']):
        raise ValueError('Different mosaic controls')
    orig=get(kit/'validation/class-index.json')['cases']['ProcessMapMosaic']['media']
    if [v['sha256']for v in stock['inputs']]!=[orig[k]['sha256']for k in INPUTS]:raise ValueError('Different grid inputs')
    same=all(r[k]==stock[k] for r in cases.values()
             for k in ('inputs','arguments','common','geotransform','shared_sha256'))
    return dict(scope='automos run on the two ProcessMapMosaic cropped-grid test inputs. Compare all native Float32 samples in the uncropped grid, count additional rows and inspect their raw ISIS Null bit patterns. The original class test verdict is retained.',
                matching_common_grid=same,measurements=cases)
if __name__=='__main__':
    probe(Path(sys.argv[1]).resolve(),Path(sys.argv[2]).resolve())
