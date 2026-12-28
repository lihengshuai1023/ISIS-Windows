"""Replay the packaged command plan through Linux in isolated scratch directories.
Keep the original measurements and pixels. Add per-band metadata only when the
full replay agrees. A result is bound to its frozen workflow and check scripts.
"""
from layout import *
import argparse,collections,concurrent.futures,hashlib,re,sys,tempfile,traceback
from data import env
sys.path.insert(0,str(a/'tests'))
from driver import process
from inventory import signature,pixel_summary

folder=build/'replay'
def profile():
    # Bind cached checks to the actual reference binaries, scientific inputs,
    # kernel inventory and numerical comparison code. Neither newly packaged
    # XML nor a changed orbit may silently reuse an earlier measurement.
    from package_identity import filehash
    plan=json.loads((out/'tests/plan.json').read_bytes())
    apps=sorted({step[0] for c in plan['cases'] for step in c['steps'] if not step[0].startswith('@')})
    tools=['driver','checks','comparison','inventory','kernel_products','pixels','products','tracking','scan_geometry','paired']
    scripts={k+'.py':filehash(a/'tests'/(k+'.py')) for k in tools}
    for name in ('replay','data'):scripts[name+'.py']=filehash(a/'tools'/(name+'.py'))
    programs={name:filehash(linux/'bin'/name) for name in apps}
    programs['libisis.so']=filehash(linux/'lib/libisis.so')
    ref=build/'reference-tools'
    custom={p.relative_to(ref).as_posix():filehash(p) for p in sorted((ref/'parent-ale').rglob('*.py'))}
    for name in ('bilinear/libreferencewarp.so','dem/libdem.so','dem/libgrid.so','projection/lib/csmplugins/libusgscsm.so'):
        custom[name]=filehash(ref/name)
    data={}
    for directory in ('data','samples'):
        for p in sorted((out/directory).rglob('*')):
            if not p.is_file() or p.name.casefold() in ('desktop.ini','thumbs.db','.ds_store'):continue
            if p.is_symlink():raise ValueError('Unexpected link '+str(p))
            data[p.relative_to(out).as_posix()]=[p.stat().st_size,filehash(p)]
    return dict(programs=programs,comparison=scripts,alternate=custom,science=signature(data),
                indexed_files=len(data),spiceql=filehash(out/'etc/SpiceQL/spiceqldb.hdf'))

def uid(c):
    # Times are informational and adjusted by the host load.
    return signature({k:v for k,v in c.items() if k not in ('windows_timeout','linux_seconds')})

def save(file,r):
    file.parent.mkdir(parents=True,exist_ok=True)
    temp=file.with_suffix('.writing')
    temp.write_text(json.dumps(r,allow_nan=False,ensure_ascii=False,indent=1)+'\n',encoding='utf8')
    os.replace(temp,file)

def replay(cases,jobs,force=False):
    base=env()
    base.update(ISIS_VALIDATION_FIXED_BIN=str(build/'reference-tools'),
                ISIS_VALIDATION_DB=str(out/'etc/SpiceQL/spiceqldb.hdf'),ISIS_SAMPLES=str(out/'samples'),
                PROJ_DATA=str(linux/'share/proj'),GDAL_DATA=str(linux/'share/gdal'),
                OMP_NUM_THREADS='1',PYTHONNOUSERSITE='1',HOME=str(w/'linhome'))
    for name in ('PYTHONPATH','DISPLAY','WAYLAND_DISPLAY','ISIS_PIXEL_REFERENCES'):base.pop(name,None)
    folder.mkdir(parents=True,exist_ok=True)
    scratch=w/'scratch'
    scratch.mkdir(parents=True,exist_ok=True)
    print('Checking the Linux execution profile and all source inputs',flush=True)
    current=profile()
    run_id=signature(current)
    save(folder/'reference-profile.json',current)
    print('Reference',run_id,'inputs',current['indexed_files'],flush=True)
    script_id=signature(current['comparison'])
    def one(c):
        key=c['id']
        if not re.fullmatch('[A-Za-z0-9_-]+',key):raise ValueError('Unsafe test id')
        file=folder/(key+'.json')
        log=folder/(key+'.log')
        fingerprint=uid(c)
        if not force and file.exists():
            obj=json.loads(file.read_bytes())
            if obj.get('case')==fingerprint and obj.get('profile')==run_id and obj['status']=='PASS':return obj
        kwargs=dict(base)
        if c.get('nac_scan'):
            kwargs['PYTHONPATH']=str(build/'reference-tools/parent-ale')
        if c.get('reference_plugin')=='projected-height':
            kwargs['ISISROOT']=str(build/'reference-tools/projection')
        with tempfile.TemporaryDirectory(dir=scratch,prefix='v-',ignore_cleanup_errors=True) as d:
            try:
                r=process(c,Path(d),kwargs,c['reference'],save=log,linux_replay=out/'validation/pixels')
                values=r.pop('observed',{}).get('files',{})
                metadata={k:v['radiometry'] for k,v in values.items() if 'radiometry' in v}
                if set(metadata)!=set(c.get('pixels',{})) and r['status']=='PASS':
                    raise ValueError('Calibration coverage does not match the image list')
                r['metadata']=metadata
            except Exception as ex:
                r=dict(id=key,status='FAIL',reason=repr(ex)[:600])
                log.write_text(traceback.format_exc(),encoding='utf8')
        r.update(case=fingerprint,scripts=script_id,profile=run_id)
        save(file,r)
        return r
    # Queue expensive cases first so a single slow workflow does not stall the tail.
    ordered=sorted(cases,key=lambda c:-c.get('linux_seconds',0))
    with concurrent.futures.ThreadPoolExecutor(max_workers=jobs) as workers:
        pending=[workers.submit(one,c) for c in ordered]
        counts=collections.Counter()
        for i,job in enumerate(concurrent.futures.as_completed(pending),1):
            r=job.result()
            counts.update([r['status']])
            if r['status']!='PASS' or i%10==0 or i==len(cases):
                print(i,len(cases),r['id'],dict(counts),r.get('reason','')[:120],flush=True)
    return int(counts['PASS']!=len(cases))

def extend(plan,root):
    current=profile()
    if json.loads((folder/'reference-profile.json').read_bytes())!=current:
        raise ValueError('Linux sources or packaged data changed after replay')
    run_id=signature(current)
    records=[]
    details={}
    for c in plan['cases']:
        key=c['id']
        r=json.loads((folder/(key+'.json')).read_bytes())
        if r.get('profile')!=run_id or r['case']!=uid(c) or r['status']!='PASS' or set(r['metadata'])!=set(c.get('pixels',{})):
            raise ValueError('Incomplete Linux replay for '+key)
        for name,meta in r['metadata'].items():
            c['reference']['files'][name]['radiometry']=meta
        records.append(r)
        details[key]=dict(plan_before_metadata=r['case'],checks=r['checks'],scripts=r['scripts'],
                         seconds=r['seconds'],pixels=pixel_summary([r]),metadata=len(r['metadata']))
    obj=dict(scope='Second Linux execution using the packaged inputs and original reference, '
             'including the explicitly listed alternate reference builds. Not a Windows result.',
             cases=len(records),profile=run_id,inputs=current,pixels=pixel_summary(records),workflows=details)
    save(root/'validation/linux-replay.json',obj)
    return plan
if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('--jobs',type=int,default=3)
    p.add_argument('--include',default='.*')
    p.add_argument('--force',action='store_true')
    args=p.parse_args()
    if not __debug__ or os.name=='nt':raise RuntimeError('Use a Linux build host with assertions enabled')
    plan=json.loads((out/'tests/plan.json').read_bytes())
    cases=[c for c in plan['cases'] if re.search(args.include,c['id'])]
    if not cases:raise ValueError('No cases')
    sys.exit(replay(cases,args.jobs,args.force))
