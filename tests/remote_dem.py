"""Public Mars DEM via STAC, independently from network SPICE selection."""
import os,sys,json,shutil,hashlib,tempfile,re
from pathlib import Path
if __name__=='__main__':sys.path.insert(0,str(Path(__file__).resolve().parent))
from spice_service import CTX_SHA
from driver import WIN,run_process
from checks import measurements,compare

def terrain(cwd,env,reference=None):
    env=env.copy()
    sample=Path(env['ISIS_SAMPLES'])/'upstream/mroCtxImage/ctxTestImage.cub'
    if hashlib.sha256(sample.read_bytes()).hexdigest()!=CTX_SHA:raise ValueError('Unexpected CTX image')
    shutil.copyfile(sample,cwd/'ctx.cub')
    (cwd/'cache').mkdir(exist_ok=True)
    db=Path(env.get('ISIS_VALIDATION_DB',Path(env['ISISROOT'])/'etc/SpiceQL/spiceqldb.hdf'))
    shutil.copyfile(db,cwd/'cache/spiceqldb.hdf')
    env.update(HOME=cwd.as_posix(),TMP=str(cwd),TEMP=str(cwd),TEMPORARY=cwd.as_posix(),TMPDIR=str(cwd),
               PWD=cwd.as_posix(),SPICEQL_CACHE_DIR=(cwd/'cache').as_posix(),GDAL_HTTP_TIMEOUT='65',
               GDAL_DISABLE_READDIR_ON_OPEN='EMPTY_DIR',CPL_VSIL_CURL_ALLOWED_EXTENSIONS='.tif,.tiff',
               GDAL_HTTP_MAX_RETRY='1',GDAL_HTTP_RETRY_DELAY='2')
    result=dict(id='WEB-Terrain',kind='network',app='spiceinit',status='FAIL')
    def call(tool,*opts):
        cmd=[str(Path(env['ISISROOT'])/'bin'/(tool+('.exe' if WIN else ''))),*opts]
        job=run_process(cmd,cwd,env,420)
        result[tool]=job
        if job['exit']!=0:
            result.update(reason=tool+' failed with remote DEM, exit '+str(job['exit']))
            return False
        return True
    if not call('spiceinit','from=ctx.cub','web=no','shape=web'):return result
    data=(cwd/'ctx.cub').read_bytes()[:60000].decode('latin1')
    # Do not count ISIS' automatic fallback to a local DEM as remote success.
    joined=re.sub(r'-?\r?\n[ \t]*','',data)
    if '/vsicurl/https://' not in joined or not re.search(r'\.tiff?',joined,re.I):
        result.update(reason='Remote GeoTIFF missing from label (possible local fallback)')
        return result
    if not call('campt','from=ctx.cub','to=point.pvl','type=image'):return result
    values=measurements((cwd/'point.pvl').read_text(errors='replace'))
    if not {'planetocentriclatitude','positiveeast360longitude','localradius'}<=set(values.get('numbers',{})):
        result.update(reason='Missing ground geometry after remote DEM')
        return result
    result.update(status='PASS',ground=values,remote_geotiff=True)
    if reference is not None:
        count,issues=compare(reference,values)
        result.update(checks=count+1,differences=issues)
        if issues:result.update(status='REVIEW',reason='Online DEM geometry changed')
    return result
if __name__=='__main__':
    job=Path(sys.argv[1]).resolve()
    job.mkdir(exist_ok=True,parents=True)
    if WIN:
        from run_suite import environment
        env=environment(job,True)
    else:env=os.environ
    obj=terrain(job,env)
    (job/'result.json').write_text(json.dumps(obj,indent=1))
    print(obj['status'],obj.get('reason',''),flush=True)
    if obj['status']!='PASS':sys.exit(1)
