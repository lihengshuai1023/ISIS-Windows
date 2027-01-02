"""Offline audit using the trusted release and the returned CUB data only."""
import json,sys,tempfile,shutil,subprocess,os
from pathlib import Path
from layout import linux,build
from review import readplan,readrun
from package_identity import filehash
from raster_recheck import measure
from science_review import require
from osgeo import gdal
import pixels

def project(kit,batch,key,info,target):
    """Reproject a local copy with the Linux solver and the actual camera table."""
    solver=build/'round7/c148.so'
    require(filehash(solver)==info['libraries']['c148.so'],'Incorrect DEM solver')
    source=batch/'images'/key/'output'
    for name in ('home/.Isis','tmp','cache'):(target/name).mkdir(parents=True)
    shutil.copyfile(source/'mocprocTruth2.cub',target/'in.cub')
    shutil.copyfile(kit/'etc/SpiceQL/spiceqldb.hdf',target/'cache/spiceqldb.hdf')
    from text_capture import environment
    env=environment()
    env.update(ISISDATA=str(kit/'data'),SPICEROOT=str(kit/'data'),ALESPICEROOT=str(kit/'data'),
               SPICEQL_CACHE_DIR=str(target/'cache'),HOME=str(target/'home'),TMPDIR=str(target/'tmp'),
               QT_QPA_PLATFORM='offscreen',LD_PRELOAD=str(solver))
    env.pop('ISIS_STABLE_WARP',None)
    with (target/'local.log').open('wb') as log:
        subprocess.run([linux/'bin/cam2map','from=in.cub','to=out.cub'],cwd=target,env=env,
            check=True,timeout=360,stdout=log,stderr=subprocess.STDOUT)
    cube=source/'mocprocTruth3.cub'
    def grid(path):
        ds=gdal.Open(str(path))
        return ds.RasterXSize,ds.RasterYSize,ds.RasterCount,ds.GetGeoTransform()
    require(grid(cube)==grid(target/'out.cub'),'Different projection grids')
    stream=pixels.freeze(target/'out.cub',target/'ref')
    return measure(cube,target/'ref',stream)

def audit(kit,batch,pair,replay=False):
    gdal.UseExceptions()
    gdal.SetConfigOption('GDAL_PAM_ENABLED','NO')
    plan,digest=readplan(kit)
    release=json.loads((kit/'release.json').read_bytes())
    report=readrun(batch,plan,digest,release['id'],kit=kit)
    errors=[s for s in report['consistency'] if s!='2047 package cases were not selected']
    require(not errors and report['finished'] and report['reported']==3 and not report['pending'],str(errors))
    control=plan['terrain_controls']
    rows={row['id']:row for row in map(json.loads,(batch/'results.jsonl').read_bytes().splitlines())}
    require(set(rows)==set(control['linux_pixels']),'Wrong case selection')
    result=dict(id=batch.name,release=release['id'],platform=report['platform'],original=report['counts'],
                terrain=report['terrain'],rasters={},same_input={},cassis={})
    for key,refs in control['linux_pixels'].items():
        files=result['rasters'][key]={}
        for name,ref in refs.items():
            item=rows[key]['raster_recheck'][name]
            image=batch/'images'/key/name
            require(not image.is_symlink() and image.resolve().is_relative_to(batch.resolve())
                    and filehash(image)==item['cube'],'Archive mismatch '+name)
            data=measure(image,kit/'validation/round8/pixels',ref)
            require(data==item['pixels'],'Recheck disagrees '+name)
            files[name]=data
        if replay and key.startswith('T-mocproc-'):
            with tempfile.TemporaryDirectory(prefix='moc-replay-') as d:
                result['same_input'][key]=project(kit,batch,key,control['linux_sources'][key],Path(d))
    root=kit/'validation/cassis-pixels'
    manifest=root/'case.json'
    data=json.loads(manifest.read_bytes())
    ret=json.loads((pair/'summary.json').read_bytes())
    require(ret['id']==pair.name and ret['release']==data['release']==release['id'] and
        set(data['tests'])==set(ret['rows']) and
        filehash(manifest)==release['cassis_extra_sha256']==ret['case_sha256'],'CaSSIS version')
    for name,ref in data['tests'].items():
        path=pair/(name+'.cub')
        row=ret['rows'][name]
        require(not path.is_symlink() and filehash(path)==row['cube'],'CaSSIS cube '+name)
        ds=gdal.Open(str(path))
        require([ds.RasterXSize,ds.RasterYSize,*ds.GetGeoTransform()]==row['grid']==ref['grid'],'Grid '+name)
        ds=None
        checked=pixels.check(path,root/'pixels',ref['pixels'])
        require(checked=={k:v for k,v in row.items() if k not in ('seconds','cube','grid')},name)
        result['cassis'][name]=checked
    return result

if __name__=='__main__':
    print(json.dumps(audit(*(Path(s).resolve() for s in sys.argv[1:4]),replay='--replay' in sys.argv[4:]),
                     indent=1,ensure_ascii=False,allow_nan=False))
