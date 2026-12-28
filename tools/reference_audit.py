"""Compare adapted Linux references to stock executables on fresh copies.

This supplementary audit preserves both results. The Linux comparison inputs
in the shipping test plan are never modified. Run in the Linux reference env.
"""
from layout import *
import argparse,sys,concurrent.futures,tempfile,collections,traceback
sys.path.insert(0,str(a/'tests'))
from package_identity import filehash
from inventory import signature,pixel_summary
directory=build/'application-controls'

def get(path):return json.loads(path.read_bytes())

def configuration():
    # These particular workflows dispatch an alternate executable. Bind it
    # independently from the main replay's complete stock command inventory.
    plan=get(out/'tests/plan.json')
    cases={p['id']:p for p in plan['cases'] if p.get('reference_fix')}
    apps=sorted({r['reference_fix'] for r in cases.values()})
    if len(cases)!=36 or len(apps)!=12:raise ValueError('Check amended application inventory')
    for c in cases.values():
        if not any(s[0]==c['reference_fix'] for s in c['steps']):raise ValueError(c['id'])
        if c.get('nac_scan') or c.get('dem_oracle') or c.get('stable_warp'):raise ValueError('Unexpected control '+c['id'])
    inputs=get(build/'replay/reference-profile.json')
    reference=build/'reference-tools'
    selected={k:filehash(reference/k) for k in apps}
    for app in apps:
        if filehash(linux/'bin'/app)!=inputs['programs'][app]:raise ValueError('Different stock '+app)
    if inputs['programs']['libisis.so']!=filehash(linux/'lib/libisis.so'):raise ValueError('Library changed')
    plugin='projection/lib/csmplugins/libusgscsm.so'
    if filehash(reference/plugin)!=inputs['alternate'][plugin]:raise ValueError('Plugin changed')
    profile=dict(replay=signature(inputs),audit=filehash(Path(__file__)),amended=selected,
                  stock={k:inputs['programs'][k]for k in apps},plugin=inputs['alternate'][plugin])
    return cases,profile

def collect(jobs):
    from replay import uid,save
    import driver
    from data import env
    cases,profile=configuration()
    directory.mkdir(exist_ok=True)
    fresh=driver.run_process
    # Some older versions cannot finish a gap or an entirely off-film search.
    # A cutoff remains visible as an ordinary TIMEOUT failure.
    def limited(cmd,cwd,e,timeout=150):
        cap=65 if Path(cmd[0]) in (linux/'bin/apollofindrx',linux/'bin/eisstitch')else 1500
        return fresh(cmd,cwd,e,min(timeout,cap))
    driver.run_process=limited
    control=build/'reference-tools'
    base=env()
    base.update(ISIS_VALIDATION_FIXED_BIN=str(control),
                ISIS_VALIDATION_DB=str(out/'etc/SpiceQL/spiceqldb.hdf'),ISIS_SAMPLES=str(out/'samples'),
                PROJ_DATA=str(linux/'share/proj'),GDAL_DATA=str(linux/'share/gdal'),
                OMP_NUM_THREADS='1',PYTHONNOUSERSITE='1')
    for name in ('PYTHONPATH','DISPLAY','WAYLAND_DISPLAY','ISIS_PIXEL_REFERENCES'):base.pop(name,None)
    def one(key,mode):
        case=cases[key]
        dest=directory/(key+'-'+mode+'.json')
        case_signature=uid(case)
        token=signature([case_signature,profile,mode])
        if dest.exists():
            prev=get(dest)
            if prev.get('key')==token and (mode=='stock' or prev.get('status')=='PASS'):return prev
        settings=base.copy()
        recipe=dict(case)
        if mode=='stock':
            recipe.pop('reference_fix')
            recipe.pop('reference_plugin',None)
        elif recipe.get('reference_plugin')=='projected-height':
            settings['ISISROOT']=str(control/'projection')
        log=dest.with_suffix('.log')
        try:
            with tempfile.TemporaryDirectory(prefix='compare-',dir=w/'scratch',ignore_cleanup_errors=True) as name:
                record=driver.process(recipe,Path(name),settings,case['reference'],save=log,linux_replay=out/'validation/pixels')
                if record['status']=='PASS':
                    metadata={k:v['radiometry']for k,v in record['observed']['files'].items() if 'radiometry' in v}
                    if metadata!=get(build/'replay'/(key+'.json'))['metadata']:
                        record.update(status='REVIEW',reason='Radiometric metadata changed')
                    record['metadata']=len(metadata)
                if case['app']=='phoemplocal':
                    record['fit']=record['observed']['stdout']['numbers']
                record.pop('observed',None)
        except Exception as exc:
            record=dict(id=key,status='FAIL',reason=repr(exc)[:400])
            log.write_text(traceback.format_exc(),encoding='utf8')
        record.update(mode=mode,key=token,case=case_signature)
        save(dest,record)
        return record
    with concurrent.futures.ThreadPoolExecutor(max_workers=jobs) as pool:
        tasks=[pool.submit(one,key,mode) for mode in ('amended','stock')
               for key in sorted(cases,key=lambda k:-cases[k]['linux_seconds'])]
        tally={n:collections.Counter() for n in ('stock','amended')}
        for i,future in enumerate(concurrent.futures.as_completed(tasks),1):
            row=future.result()
            tally[row['mode']][row['status']]+=1
            print(i,len(tasks),row['id'],row['mode'],row['status'],row.get('reason','')[:110],flush=True)
    print(tally,flush=True)
    return int(tally['amended']['PASS']!=len(cases))

def audit(kit):
    cases,profile=configuration()
    ledger=get(kit/'validation/linux-replay.json')
    if ledger['profile']!=profile['replay']:raise ValueError('Outdated Linux workflow controls')
    bycase={}
    counts={}
    for key,c in sorted(cases.items()):
        row=dict(app=c['reference_fix'],projected=c.get('reference_plugin')=='projected-height')
        bycase[key]=row
        for mode in ('stock','amended'):
            r=get(directory/(key+'-'+mode+'.json'))
            status=r['status']
            case=ledger['workflows'][key]['plan_before_metadata']
            if (r['id']!=key or r['mode']!=mode or r['case']!=case or
                r['key']!=signature([case,profile,mode])):raise ValueError('Different controls '+key)
            if mode=='amended' and status!='PASS':raise ValueError('Amended replay differs '+key)
            counts.setdefault(mode,collections.Counter())[status]+=1
            item={k:r[k]for k in ('status','reason','checks','metadata','fit','differences','pixels') if k in r}
            item['steps']=[{k:s[k] for k in ('tool','exit')}for s in r.get('steps',[])]
            row[mode]=item
    fit=get(build/'fit-check.json')
    for mode,tag in (('stock','stock'),('amended','direct_residuals')):
        result=bycase['T-phoemplocal-case01'][mode]['fit']
        for k in ('LimbDarkeningParameter','BestFitMultiplier','RMSErrorOfFit'):
            if result[k.lower()]!=fit[tag][k]:raise ValueError('Review independent fit '+mode)
    return dict(scope='Supplemental Linux comparison for all workflows using an amended executable. Both columns use the same packaged measurements as the target. Stock also uses the installed plugin for the two projected cameras. Exit -10001 means timeout. No Windows results are counted here.',
        counts=counts,profile=profile,cases=bycase,photometry=fit)
if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('--jobs',type=int,default=2)
    args=p.parse_args()
    sys.exit(collect(args.jobs))
