"""Control for the MDIS calibration path selected when a Mercury DEM becomes available.
Reproduce the old result by excluding exactly the one named DEM from a private
read-only view. Then rerun the entire Linux workflow with all the mission data.
"""
from layout import *
from data import env
from reference import run
from package_identity import filehash
from driver import process
from inventory import signature
import argparse,re,tempfile,shutil,math

case_id='T-mdiscal-contamination'
input_name='input/EW0217136166F.spiceinited.cub'
output_name='output/contamination_day_1.spiceinited.cub'
dem='base/dems/MSGR_DEM_USG_EQ_I_V02_prep.cub'
dest=build/'mercury-check'
final=w/'results/chains'
def get(file):return json.loads(file.read_bytes())
def metrics(file):
    section=file.read_text(errors='replace').split('["mdiscal", "from='+input_name+'"')[-1]
    return {k:float(re.search(r'(?m)^\s*'+k+r'\s*=\s*(\S+)',section)[1])for k in
        ('SolarDistance','IOFFactor','FilterIrradianceFactor','EmpiricalCorrectionFactor')}
def isolated(folder,dataset,parts):
    folder.mkdir()
    for item in dataset.iterdir():
        if item.name!=parts[0]:
            (folder/item.name).symlink_to(item,target_is_directory=item.is_dir())
        elif len(parts)>1:isolated(folder/item.name,item,parts[1:])
def check():
    dest.mkdir(exist_ok=True,parents=True)
    for suffix in ('.json','.log'):
        name=case_id+suffix
        for folder,location in ((final,'previous'),(build/'replay','detection')):
            file=dest/location/name
            file.parent.mkdir(exist_ok=True)
            if not file.exists():shutil.copy2(folder/name,file)
    old=get(dest/'previous'/(case_id+'.json'))
    first=get(dest/'detection'/(case_id+'.json'))
    if old['status']!='PASS' or first['status']!='REVIEW':raise ValueError('Need the original discrepancy')
    different={k for k,v in first['pixels'].items() if v['status']!='EXACT'}
    if different!={output_name}:raise ValueError('Investigate additional differences')
    srcfile=Path(old['case']['inputs'][input_name])
    with srcfile.open('rb')as s:
        if not re.search(rb'ShapeModel\s*=\s*\$'+re.escape(dem.encode()),s.read(32768)):
            raise ValueError('Missing explicit Mercury DEM in the image')
    if not (out/'data'/dem).is_file():raise FileNotFoundError(dem)
    step=old['case']['steps'][-1]
    if step[:3]!=['mdiscal','from='+input_name,'to='+output_name]:raise ValueError('Expected MDIS test step')
    control=dict(old['case'],steps=[step],inputs={input_name:str(srcfile)})
    print('Running Linux calibration with the one registered DEM omitted from an isolated view',flush=True)
    with tempfile.TemporaryDirectory(dir=w/'scratch',prefix='mercury-')as directory:
        wd=Path(directory)
        source=wd/'data'
        isolated(source,out/'data',Path(dem).parts)
        if (source/dem).exists():raise ValueError('Excluded asset visible')
        config=env()
        config.update(ISISDATA=str(source),SPICEROOT=str(source),ALESPICEROOT=str(source),
             ISIS_VALIDATION_DB=str(out/'etc/SpiceQL/spiceqldb.hdf'),ISIS_PIXEL_REFERENCES=str(dest/'baseline'),
             ISIS_SAMPLES=str(out/'samples'),PROJ_DATA=str(linux/'share/proj'),GDAL_DATA=str(linux/'share/gdal'),
             PYTHONNOUSERSITE='1',OMP_NUM_THREADS='1')
        for key in ('PYTHONPATH','DISPLAY','WAYLAND_DISPLAY'):config.pop(key,None)
        no_dem=process(control,wd/'test',config,save=dest/'without.log')
    before=metrics(dest/'without.log')
    if no_dem['status']!='PASS' or no_dem['pixels'][output_name]!=old['pixels'][output_name] or before!=metrics(dest/'previous'/(case_id+'.log')):
        raise ValueError('The DEM does not fully explain the old result')
    print('Old output reproduced pixel for pixel',before,flush=True)
    fresh,=run([old['case']],'chains',1,True,dest/'refreshed')
    if fresh['status']!='PASS':raise ValueError('Full Linux calibration did not complete')
    after=metrics(dest/'refreshed'/(case_id+'.log'))
    if after!=metrics(dest/'detection'/(case_id+'.log')):raise ValueError('Not reproducible')
    changed={k for k in fresh['pixels'] if old['pixels'].get(k)!=fresh['pixels'][k]}
    if (len(fresh['pixels'])!=10 or changed!={output_name} or fresh['pixels'][output_name]['sha256']!=first['pixels'][output_name]['sha256']
          or set(fresh['reference']['files'])!=set(old['reference']['files'])):raise ValueError('Product set changed')
    if not all(before[key]==after[key]for key in ('FilterIrradianceFactor','EmpiricalCorrectionFactor')):
        raise ValueError('Different calibration tables')
    if not math.isclose((after['SolarDistance']/before['SolarDistance'])**2,
                 after['IOFFactor']/before['IOFFactor'],abs_tol=1e-12,rel_tol=0):
        raise ValueError('Inconsistent solar distance correction')
    summary=dict(scope='Linux MDIS calibration control. Same input, kernel index, ISIS executable and filter coefficients. Only the DEM named by the image was omitted in the comparison run.',
          id=case_id,dem=dem,dem_sha256=filehash(out/'data'/dem),input_sha256=filehash(srcfile),
          application_sha256=filehash(linux/'bin/mdiscal'),previous_profile=first['profile'],
          comparison=first['pixels'][output_name],without_dem=before,with_dem=after,
          previous_output=old['pixels'][output_name],refreshed_output=fresh['pixels'][output_name],
          unaffected=sorted(set(fresh['pixels'])-changed),image=output_name)
    (dest/'mercury-control.json').write_text(json.dumps(summary,indent=1)+'\n')
    print('One changed image, nine unchanged. New control',after,flush=True)
def apply():
    proof=get(dest/'mercury-control.json')
    if proof['dem_sha256']!=filehash(out/'data'/dem) or proof['application_sha256']!=filehash(linux/'bin/mdiscal'):
        raise ValueError('Rerun the Mercury control')
    previous=get(dest/'previous'/(case_id+'.json'))
    fresh=get(dest/'refreshed'/(case_id+'.json'))
    if (fresh['case']!=previous['case'] or fresh['pixels'][output_name]!=proof['refreshed_output']
         or fresh['status']!='PASS'):raise ValueError('Control changed')
    for suffix in ('.log','.json'):
        name=case_id+suffix
        if filehash(final/name) not in (filehash(dest/'previous'/name),filehash(dest/'refreshed'/name)):
            raise ValueError('Existing record changed')
        temp=(final/name).with_suffix('.writing')
        shutil.copyfile(dest/'refreshed'/name,temp)
        temp.replace(final/name)
    print('Updated the Linux MDIS reference. Materialize and replay independently.',flush=True)
if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('--apply',action='store_true')
    if p.parse_args().apply:apply()
    else:check()
