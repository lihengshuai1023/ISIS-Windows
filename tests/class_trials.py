"""Run each upstream unitTest in its own disposable source and data hierarchy."""
from pathlib import Path
import json,zipfile,os,shutil,hashlib,re,functools
from class_compare import compare,checksum,portable,verdict
WIN=os.name=='nt'
from package_identity import filehash

@functools.lru_cache(maxsize=2)
def catalog(directory):
    return json.loads((directory/'class-index.json').read_bytes())['cases']

def prepare(key,item,exe,kit,val,folder,original):
    from driver import below
    if not re.fullmatch(r'[A-Za-z0-9_]+',key) or item['folder'].split('/')[-1]!=key:raise ValueError(key)
    src=below(folder,item['folder'])
    src.mkdir(parents=True)
    with zipfile.ZipFile(val/'class-fixtures.zip') as z:
        for name,tag in item['fixtures'].items():
            data=z.read(key+'/'+name)
            if hashlib.sha256(data).hexdigest()!=tag:raise ValueError('Unexpected fixture '+name)
            p=below(src,name)
            p.parent.mkdir(parents=True,exist_ok=True)
            p.write_bytes(data)
    truth=(src/(key+'.truth')).read_text(encoding='utf8',errors='ignore')
    for name,info in item['media'].items():
        tag=info['sha256']
        location=info['path']
        if not re.fullmatch(r'[a-f0-9]{64}',tag):raise ValueError(tag)
        if location=='validation/class-data/'+tag:source=val/'class-data'/tag
        elif location=='samples/fixtures/'+tag[:2]+'/'+tag:source=below(kit,location)
        else:raise ValueError(location)
        p=below(folder,name)
        p.parent.mkdir(parents=True,exist_ok=True)
        if p.exists():raise ValueError('Overlapping fixture '+name)
        shutil.copyfile(source,p)
        if filehash(p)!=tag:raise ValueError('Unexpected fixture '+name)
    target=src/('unitTest.exe' if WIN else 'unitTest')
    shutil.copy(exe,target)
    for name in ['home/.Isis','cache','tmp']:(folder/name).mkdir(parents=True)
    shutil.copyfile(kit/'etc/SpiceQL/spiceqldb.hdf',folder/'cache/spiceqldb.hdf')
    env=original.copy()
    env.update(TEMP=str(folder/'tmp'),TMP=str(folder/'tmp'),TMPDIR=str(folder/'tmp'),TEMPORARY=(folder/'tmp').as_posix(),
            HOME=(folder/'home').as_posix(),USERPROFILE=str(folder/'home'),PWD=src.as_posix(),
            SPICEQL_CACHE_DIR=(folder/'cache').as_posix(),ISISTESTDATA=folder.as_posix(),
            QT_QPA_PLATFORM='offscreen',QT_FORCE_STDERR_LOGGING='1',USER='isis-test',HOST='native',TZ='UTC',OPENBLAS_NUM_THREADS='1')
    # Self-contained DSK inputs use the original aliases from the cube
    # labels. Keep their small kernel subset private so additional models
    # never affect selection in the independent command-line replay.
    missions={name.split('/')[1] for name in item['media'] if name.startswith('data/')}
    if missions and key not in ('Kernels','NaifDskPlateModel','UniversalGroundMap'):
        if not missions<={'hayabusa','rosetta','mariner10'}:raise ValueError(missions)
        # The negative Mariner test passes a Hayabusa cube to the wrong camera.
        # Keep the source kernels available until the expected failure point.
        if 'mariner10' in missions:missions.add('hayabusa')
        local=folder/'data'
        for mission in sorted(missions|{'base'}):
            for directory in ('fk','ik','iak','pck','lsk','sclk','tspk','spk','ck'):
                if mission=='base' and directory=='spk':continue
                location=Path(mission,'kernels',directory)
                original_dir=kit/'data'/location
                if original_dir.exists():shutil.copytree(original_dir,local/location,dirs_exist_ok=True)
        if 'mariner10' in missions:
            # Master reseau labels are calibrations, outside kernels/.
            for camera in 'ab':
                name='mariner10/reseaus/mar10'+camera+'MasterReseaus.pvl'
                (local/name).parent.mkdir(parents=True,exist_ok=True)
                shutil.copyfile(kit/'data'/name,local/name)
            dst=local/'base/kernels/spk/de405.bsp'
            dst.parent.mkdir(parents=True,exist_ok=True)
            shutil.copyfile(kit/'data/base/kernels/spk/de405.bsp',dst)
        env.update(ISISDATA=local.as_posix(),SPICEROOT=local.as_posix(),ALESPICEROOT=local.as_posix())
    return target,src,env,truth

def run(key,item,exe,kit,val,folder,env,log,limit,host=None):
    target,src,env,truth=prepare(key,item,exe,kit,val,folder,env)
    from driver import run_process
    process=run_process([str(target) if WIN else './unitTest'],src,env,limit)
    text=process.pop('text')
    log.write_text(text,encoding='utf8',newline='\n')
    observed=portable(text,folder,env)
    upstream=compare(truth,text,item,strict=False)
    cross=compare(host['text'],observed,item) if host else None
    code=process['exit']
    result=dict(output=checksum(text),normalized=checksum(observed),upstream=upstream)
    if host:
        result.update(cross=cross,linux_exit=host['exit'],linux_sha256=checksum(host['text']))
    status,reason=verdict(code,upstream,cross,host['exit'] if host else 0)
    process.update(details=result,checks=1+(cross or upstream)['checks'],status=status)
    if reason:
        process.update(reason=reason,detail=str((cross or {}).get('first') or upstream.get('first') or text[-480:])[:580])
    if key=='ProcessMapMosaic' and code==0:
        import mosaic_review
        current=mosaic_review.measure(folder,env,log,limit)
        result['grid']=current
        if host:
            control=host['details']['grid']
            result.update(linux_grid=control,same_common_grid=mosaic_review.match(control,current))
            process['checks']+=3
            if not result['same_common_grid']:
                process.update(status='REVIEW',reason='Common mosaic grid or Null border differs')
    if WIN and key=='Mariner10Camera' and code==0:
        # Only this case's private copies are moved. Missing master calibration
        # once caused a dangling distortion-map pointer on constructor failure.
        # The test program catches the ISIS exception and returns normally.
        master=folder/'data/mariner10/reseaus/mar10aMasterReseaus.pvl'
        saved=master.with_suffix('.saved')
        master.rename(saved)
        try:
            fault=run_process([str(target)],src,env,limit)
        finally:
            saved.rename(master)
        message=fault['text']
        with log.open('a',encoding='utf8',newline='\n')as f:
            f.write('\n--- Missing master reseau calibration (expected error) ---\n'+message)
        result['missing_reseau']=dict(exit=fault['exit'],output=checksum(message),
                expected_error='Unable to create distortion map' in message and master.name in message)
        process['checks']+=2
        if fault['exit']!=0 or not result['missing_reseau']['expected_error']:
            process.update(status='FAIL',reason='Missing reseau calibration error handling, exit '+str(fault['exit']),
                           detail=message[-500:])
    return process,observed

def execute(c,kit,folder,env,log):
    val=kit/'validation'
    key=c['app']
    item=catalog(val)[key]
    with zipfile.ZipFile(val/'class-linux.zip') as bundle:
        host=json.loads(bundle.read(key+'.json'))
    if host['exit']!=c['linux_exit'] or checksum(host['text'])!=c['linux_sha256']:
        raise ValueError('Class reference mismatch '+key)
    row,_=run(key,item,val/'class-bin'/(key+'.exe'),kit,val,folder,env,log,c['timeout'],host)
    verify(c,row)
    return row

def verify(c,row):
    if row['status']=='FAIL':return
    d=row['details']
    if d['linux_sha256']!=c['linux_sha256'] or d['linux_exit']!=c['linux_exit']:
        raise ValueError('Unexpected Linux reference')
    required=1+d['cross']['checks']
    valid_grid=True
    if c.get('app')=='ProcessMapMosaic':
        from mosaic_review import match
        required+=3
        valid_grid=match(c['linux_grid'],d['grid'])
        if d['linux_grid']!=c['linux_grid'] or valid_grid!=d['same_common_grid']:
            raise ValueError('Inconsistent cropped mosaic grid')
    if c.get('app')=='Mariner10Camera':
        fault=d['missing_reseau']
        if fault['exit']!=0 or not fault['expected_error'] or not re.fullmatch('[a-f0-9]{64}',fault['output']):
            raise ValueError('Expected controlled missing-calibration error')
        required+=2
    if row['checks']!=required:raise ValueError('Inconsistent class check count')
    for k in ('output','normalized'):
        if not re.fullmatch('[a-f0-9]{64}',d[k]):raise ValueError('Invalid class transcript digest')
    for name in ('upstream','cross'):
        check=d[name]
        if check['abs_tol']!=c['abs_tol']:raise ValueError('Changed class tolerance')
        if check['status']=='MATCH' and (check['errors'] or check['lines']!=check['expected_lines'] or
            check['max_abs']>check['abs_tol'] or (name=='cross' and not check['checks'])):
            raise ValueError('Inconsistent class comparison')
    expected=verdict(row['exit'],d['upstream'],d['cross'],d['linux_exit'])[0]
    if row['status']!=(expected if valid_grid else 'REVIEW'):
        raise ValueError('Invalid class verdict')
