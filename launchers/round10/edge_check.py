"""Run a separate cam2map build on this batch's two MOC calibrated cubes."""
import argparse,concurrent.futures,json,os,re,shutil,sys,tempfile,time,traceback
from pathlib import Path
here=Path(__file__).resolve().parent
root=here.parents[1]
sys.path.insert(0,str(root/'tests'))
from run_suite import environment
from driver import run_process
from package_identity import filehash
from inventory import signature
KEYS=('T-mocproc-case01','T-mocproc-case02')

def read(p):return json.loads(p.read_bytes())
def require(ok,message):
    if not ok:raise ValueError(message)

def inputs(batch):
    rows={}
    for row in map(json.loads,(batch/'results.jsonl').read_bytes().splitlines()):
        if row['id'] not in KEYS:continue
        sig=row.pop('digest')
        require(row['id'] not in rows and sig==signature(row),'Repeated or corrupt MOC result')
        rows[row['id']]=row
    require(set(rows)==set(KEYS),'Missing original MOC tests')
    return rows

def source(batch,key,row):
    folder=batch/'images'/key/'output'
    for n in ('mocprocTruth2.cub','mocprocTruth3.cub'):
        f=folder/n
        require(not f.is_symlink() and f.resolve().is_relative_to(batch.resolve()) and
                filehash(f)==row['raster_recheck']['output/'+n]['cube'],'Calibration or default projection changed')
    return folder

def project(batch,folder,key,src):
    dest=folder/key
    dest.mkdir()
    with tempfile.TemporaryDirectory(prefix='moc-') as path:
        path=Path(path)
        for sub in ('tmp','cache','home/.Isis'):(path/sub).mkdir(parents=True)
        env=environment(path,True)
        shutil.copyfile(src/'mocprocTruth2.cub',path/'in.cub')
        shutil.copyfile(root/'etc/SpiceQL/spiceqldb.hdf',path/'cache/spiceqldb.hdf')
        result=run_process([str(here/'bin/cam2map.exe'),'from=in.cub','to=out.cub'],path,env,900)
        (dest/'cam2map.log').write_text(result['text'],encoding='utf8')
        require(result['exit']==0,'Edge reprojection failed '+key)
        shutil.copyfile(path/'out.cub',dest/'out.cub')
    print(key,'saved edge projection',result['seconds'],'seconds',flush=True)

def measure(base,batch,folder,rows,ref):
    from osgeo import gdal
    import numpy as np
    import raster_recheck
    gdal.UseExceptions()
    gdal.SetConfigOption('GDAL_PAM_ENABLED','NO')
    def array(file):
        ds=gdal.Open(str(file))
        require(ds.RasterCount==1 and ds.GetRasterBand(1).DataType==gdal.GDT_Float32,'Unexpected raster')
        return ds.ReadAsArray(),ds.GetGeoTransform(),ds.GetProjection()
    results={}
    for key in KEYS:
        src=source(batch,key,rows[key])
        out=folder/key/'out.cub'
        require(out.is_file() and not out.is_symlink() and out.resolve().is_relative_to(batch.resolve()),
                'Missing or invalid edge image '+key)
        raw,grid,projection=array(src/'mocprocTruth3.cub')
        new,grid2,projection2=array(out)
        require(raw.shape==new.shape and grid==grid2 and projection==projection2,'Projection grid changed')
        m=raw.view('<u4')!=new.view('<u4')
        y,x=np.where(m)
        require(np.all(raw.view('<u4')[m]==0xff7ffffb) and np.all(np.isfinite(new[m])&(np.abs(new[m])<1e30)),
                'Overwrote a non-Null value or introduced a special pixel')
        changed=[[int(i)+1,int(j)+1,float(new[j,i])] for j,i in zip(y,x)]
        check=raster_recheck.measure(out,base/'pixels',ref[key]['pixels'])
        ok=changed==ref[key]['restored'] and (check['status']=='EXACT' or
            (check['status']=='CLOSE' and not check.get('uncomparable') and
             not check['special'] and not check['over'] and check['max_ulp']==1))
        results[key]=dict(status='MATCH' if ok else 'CHECK',cube=filehash(out),restored=changed,
                          pixels=check,calibration=filehash(src/'mocprocTruth2.cub'),
                          original=filehash(src/'mocprocTruth3.cub'))
    return results

def main():
    p=argparse.ArgumentParser()
    p.add_argument('--results',type=Path,default=root/'results')
    p.add_argument('--batch',help=argparse.SUPPRESS)
    opt=p.parse_args()
    output=opt.results.resolve()
    name=opt.batch or (output/'LATEST.txt').read_text(encoding='ascii').strip()
    require(re.fullmatch(r'\d{8}-\d{6}Z-[a-f0-9]{8}',name) and name!=os.environ.get('ISIS_LAST_BEFORE_29'),'Need a new batch')
    batch=output/name
    require(not batch.is_symlink() and batch.resolve().parent==output,'Unexpected results path')
    meta=read(root/'release.json')
    run=read(batch/'run.json')
    manifest=here/'control.json'
    ref=read(manifest)
    require(meta['edge_sha256']==filehash(manifest) and run['id']==name and
            run['release']==meta['id']==ref['release'] and meta['plan_sha256']==run['plan_sha256'],
            'Unexpected build or control data')
    if not opt.batch:
        require(run['finished'] and run['completed']==run['selected']==29 and
                set(run['tests'])==set((root/'tests/review-29-ids.txt').read_text().splitlines()),
                'Incomplete or unexpected 29-case run')
    for path,h in ref['files'].items():
        require(filehash(here/path)==h,'Edge reference or executable changed '+path)
    dest=batch/'MOC-edge'
    dest.mkdir()
    rows=inputs(batch)
    print('MOC independent check - keep this drive connected until both projections finish.',flush=True)
    try:
        with concurrent.futures.ThreadPoolExecutor(max_workers=2) as pool:
            jobs=[pool.submit(project,batch,dest,k,source(batch,k,rows[k])) for k in KEYS]
            for j in jobs:j.result()
        result=measure(here,batch,dest,rows,ref['tests'])
        final='MATCH' if all(v['status']=='MATCH' for v in result.values()) else 'CHECK'
        data=dict(batch=name,release=run['release'],control=meta['edge_sha256'],status=final,tests=result)
        (dest/'summary.json').write_text(json.dumps(data,indent=1,allow_nan=False)+'\n',encoding='utf8')
        for key,row in result.items():
            print(key,row['status'],'restored pixels',len(row['restored']),'outside tolerance',row['pixels'].get('over'),flush=True)
        print('MOC EDGE FINISHED 2 / 2',final,flush=True)
        return int(final!='MATCH')
    except Exception:
        (dest/'error.log').write_text(traceback.format_exc(),encoding='utf8')
        raise
if __name__=='__main__':sys.exit(main())
