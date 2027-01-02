"""Read the historical references while exercising the actual library default."""
import argparse,concurrent.futures,datetime,json,os,secrets,sys,tempfile,traceback,shutil
from pathlib import Path
here=Path(__file__).resolve().parent
root=here.parents[1]
sys.path.insert(0,str(root/'tests'))
from run_suite import environment
from package_identity import filehash
from driver import run_process

def main():
    parser=argparse.ArgumentParser()
    parser.add_argument('output',nargs='?',type=Path,default=root/'results')
    parser.add_argument('--active-only',action='store_true')
    opt=parser.parse_args()
    output=opt.output.resolve()
    job='CaSSIS-'+datetime.datetime.now(datetime.timezone.utc).strftime('%Y%m%d-%H%M%SZ-')+secrets.token_hex(4)
    dest=output/job
    dest.mkdir(parents=True)
    print('CaSSIS four-band check. Extended precision is the library default.',flush=True)
    print('Pixel reports',dest,flush=True)
    try:
        ref=json.loads((here/'case.json').read_bytes())
        meta=json.loads((root/'release.json').read_bytes())
        if filehash(here/'case.json')!=meta['cassis_extra_sha256'] or meta['id']!=ref['release']:
            raise ValueError('CaSSIS comparison version mismatch')
        for path,h in ref['files'].items():
            if filehash(root/path)!=h:raise ValueError('Different reference or executable '+path)
        from osgeo import gdal
        import pixels
        gdal.UseExceptions()
        gdal.SetConfigOption('GDAL_PAM_ENABLED','NO')
        def run(pair):
            mode,channel=pair
            label=mode+'-'+channel
            try:
                with tempfile.TemporaryDirectory(prefix='cassis-',ignore_cleanup_errors=True) as temp:
                    folder=Path(temp)
                    for d in ('home/.Isis','cache','tmp'):(folder/d).mkdir(parents=True)
                    env=environment(folder,True)
                    # "default-*" keys in case.json belong to the former default.
                    # Leave the new default unset to detect regressions in the DLL.
                    env.pop('ISIS_STABLE_WARP',None)
                    if mode=='default':env['ISIS_STABLE_WARP']='0'
                    shutil.copyfile(here/(channel+'framelet.cub'),folder/'input.cub')
                    shutil.copyfile(here/'equi.map',folder/'equi.map')
                    command=[str(root/'bin/cam2map.exe'),'from=input.cub','to=image.cub','map=equi.map']
                    reply=run_process(command,folder,env,1800)
                    (dest/(label+'.log')).write_bytes(reply['text'].encode('utf8'))
                    if reply['exit']:raise RuntimeError('cam2map exit '+str(reply['exit']))
                    image=folder/'image.cub'
                    info=ref['tests'][label]
                    ds=gdal.Open(str(image))
                    grid=[ds.RasterXSize,ds.RasterYSize,*ds.GetGeoTransform()]
                    ds=None
                    if grid!=info['grid']:raise ValueError('Grid changed')
                    result=pixels.check(image,here/'pixels',info['pixels'])
                    # Retain the actual raster for a fresh, offline comparison on return.
                    target=dest/(label+'.cub')
                    shutil.copyfile(image,target)
                    result.update(cube=filehash(target),seconds=reply['seconds'],grid=grid)
            except Exception as exc:
                result=dict(status='ERROR',reason=type(exc).__name__+' '+str(exc)[:220])
                (dest/(label+'.error.txt')).write_text(traceback.format_exc(),encoding='utf8')
            print(label.replace('default-','legacy-'),result['status'],'outside tolerance',result.get('over','?'),flush=True)
            (dest/(label+'.json')).write_text(json.dumps(result,indent=1,allow_nan=False),encoding='ascii')
            return label,result
        modes=('extended',) if opt.active_only else ('default','extended')
        jobs=[(mode,c) for mode in modes for c in ('pan','nir','blu','red')]
        with concurrent.futures.ThreadPoolExecutor(max_workers=min(os.cpu_count() or 1,4)) as pool:
            rows=dict(pool.map(run,jobs))
        summary=dict(id=job,release=meta['id'],case_sha256=meta['cassis_extra_sha256'],rows=rows,
                     selection={m:('legacy-0' if m=='default' else 'library-default') for m in modes})
        (dest/'summary.json').write_text(json.dumps(summary,indent=1,allow_nan=False),encoding='ascii')
        with (dest/'pixels.tsv').open('w',encoding='utf-8-sig') as file:
            print('模式和通道\t状态\t总像元\t变化\t超差\t最大绝对差',file=file)
            for name,r in rows.items():
                print(name.replace('default-','legacy-'),*(r.get(k,'') for k in ('status','samples','different','over','max_abs')),sep='\t',file=file)
        return int(any(r['status'] not in ('EXACT','CLOSE') for r in rows.values()))
    except Exception:
        (dest/'fatal.log').write_text(traceback.format_exc(),encoding='utf8')
        raise

if __name__=='__main__':sys.exit(main())
