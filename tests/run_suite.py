"""Run every native executable and compare independently computed Linux measurements.
Can be stopped and repeated. Every run has an independent report directory.
"""
import os,sys,json,csv,time,datetime,traceback,tempfile,secrets,re,threading,shutil,platform
import argparse,collections,concurrent.futures,contextlib,ctypes,hashlib,subprocess
from pathlib import Path
HERE=Path(__file__).resolve().parent
ROOT=HERE.parent
BIN=ROOT/'bin'
sys.path.insert(0,str(HERE))
from inventory import GUI,inventory,readplan,signature,pixel_summary
def on_ac_keep_awake():
    # Refresh the Windows idle sleep timer for an active batch on AC power.
    # This does not change any power plan, hold the screen on, prevent manual
    # sleep or hold a request across a crash or an unplugged power cord.
    state=(ctypes.c_ubyte*12)()
    k=ctypes.windll.kernel32
    if k.GetSystemPowerStatus(ctypes.byref(state)) and state[0]==1:
        k.SetThreadExecutionState(1)

def platform_name():
    if os.name!='nt':raise RuntimeError('Start with the bundled Windows python.exe')
    try:
        version=ctypes.WinDLL('ntdll').wine_get_version
        version.restype=ctypes.c_char_p
        return 'Wine '+version().decode('ascii')
    except (AttributeError,OSError):return 'Windows '+platform.version()
def environment(parent,headless=False):
    from data_environment import clear_data_aliases
    env=os.environ.copy()
    env.pop('ISIS_MOC_EDGE',None)
    env.pop('ISIS_HIJITTER_KEEP_FIRST_PASS',None)
    env.pop('ISIS_HIJITTER_PITCH',None)
    env.pop('ISIS_APPJIT_RATE_FROM_HIJITTER',None)
    env.pop('ISIS_PRECISE_ROTATIONS',None)
    clear_data_aliases(env,ROOT)
    for k in ('PYTHONPATH','PYTHONHOME','QT_PLUGIN_PATH','GDAL_DRIVER_PATH','ISIS_WIN_GUI_TEST','ISIS_WIN_GUI_CASE','ISIS_WIN_IPCE_CONTENT','ISIS_STABLE_WARP',
              'QT_QPA_PLATFORM_PLUGIN_PATH','SPICEQL_REST_URL','SPICEQL_CONFIG_DIR','SPICEQL_REST_URL_ROOT'):
        env.pop(k,None)
    env.update(ISISROOT=ROOT.as_posix(),ISISDATA=(ROOT/'data').as_posix(),
        ISIS_SAMPLES=(ROOT/'samples').as_posix(),SPICEROOT=(ROOT/'data').as_posix(),
        ALESPICEROOT=(ROOT/'data').as_posix(),CONDA_PREFIX=ROOT.as_posix(),
        HOME=parent.as_posix(),USERPROFILE=str(parent),USER='isis-test',HOST='native',SPICEQL_CACHE_DIR=(parent/'cache').as_posix(),
        PYTHONDONTWRITEBYTECODE='1',PYTHONNOUSERSITE='1',PYTHONUTF8='1',PYTHONSAFEPATH='1',
        GDAL_DATA=(ROOT/'share/gdal').as_posix(),PROJ_DATA=(ROOT/'share/proj').as_posix(),
        PROJ_LIB=(ROOT/'share/proj').as_posix(),CSPICE_SHARED_LIB=(BIN/'libcspice.dll').as_posix(),
        CURL_CA_BUNDLE=(ROOT/'lib/python3.14/site-packages/certifi/cacert.pem').as_posix(),
        QT_QPA_PLATFORM='offscreen' if headless else 'windows',QT_PLUGIN_PATH=(ROOT/'3rdParty/plugins').as_posix(),
        QT_QPA_PLATFORM_PLUGIN_PATH=(ROOT/'3rdParty/plugins/platforms').as_posix(),QT_OPENGL='software',
        OMP_NUM_THREADS='1',OPENBLAS_NUM_THREADS='1',MKL_NUM_THREADS='1',NUMEXPR_NUM_THREADS='1',
        TEMP=str(parent),TMP=str(parent),TMPDIR=str(parent),TEMPORARY=parent.as_posix(),PWD=parent.as_posix(),
        PATH=str(BIN)+';'+env.get('PATH',''))
    return env
def summaryitem(c):
    return {k:c[k] for k in ['id','app','kind']}
def localtest(c,folder,env,plan,log):
    from driver import run_process
    r=summaryitem(c)
    app=c['app']
    kind=c['kind']
    marker=None
    valid_rc=0
    limit=80
    cmd=[str(BIN/(app+'.exe'))]
    if kind=='plugin-api':
        from comparison import compare
        file=c['file']
        if not file.startswith('@samples@/fixtures/'):raise ValueError('Invalid sensor fixture')
        shutil.copyfile(ROOT/'samples'/file[10:],folder/'model.json')
        cmd=[str(ROOT/'validation/model_probe.exe'),'model.json',*c['args']]
        info=run_process(cmd,folder,env,210)
        text=info.pop('text')
        log.write_text(text[-64000:],encoding='utf8')
        r.update(info)
        if info['exit']:
            r.update(status='FAIL',reason='CSM plugin exit '+str(info['exit']),detail=text[-1000:])
            return r
        values={}
        for line in text.splitlines():
            row=line.split()
            if not row or row[0] not in c['reference']:continue
            values[row[0]]=row[1] if row[0]=='model' else list(map(float,row[1:]))
        count,issues=compare(c['reference'],values)
        r.update(status='REVIEW' if issues else 'PASS',checks=count,observed=values)
        if issues:r.update(differences=issues,reason='Plugin mismatch in '+issues[0]['key'])
        return r
    if kind=='interface':
        if app=='isiscomplete':
            cmd.append('stats')
            marker=r'complete\s+stats'
        elif app=='isisui':
            cmd+=['stats','-help']
            marker=r'\bFROM\s*='
        else:
            cmd.append('-help')
            names=plan['apps'][app]['help_names']
            marker=(r'(?im)^\s*(?:'+'|'.join(map(re.escape,names))+r')\s*=') if names else None
    elif kind=='window':
        if c.get('data_trial'):
            from gui_scene import run
            r.update(run(ROOT,folder,env,app,log,c.get('project',False)))
            return r
        env['ISIS_WIN_GUI_TEST']='1'
        if app=='qview':
            limit=200
            (folder/'cache').mkdir(exist_ok=True)
            shutil.copyfile(ROOT/'etc/SpiceQL/spiceqldb.hdf',folder/'cache/spiceqldb.hdf')
            shutil.copyfile(ROOT/c.get('scene','samples/network/cube1.cub'),folder/'test.cub')
            cmd+=['-new','test.cub']
        elif app not in GUI:cmd+=['-gui']
    elif kind=='decompressor':
        if app=='vdcomp':
            cmd.append('help')
            marker='PDS Image Decompression Program'
        else:
            cmd+=['does-not-exist.img','no-output.img']
            marker=r"Can.t open does-not-exist.img"
        valid_rc=1
    elif kind=='script':
        limit=240
        cmd=[str(BIN/'python.exe'),'-I','-B','-X','utf8',str(BIN/(app+'.py'))]
        if app=='findFeaturesSegment':
            cmd+=['-help']
            marker=r'(?im)^\s*(?:MATCH|FROM|ONET|NL)\s*='
        else:
            cmd+=['--help']
            marker=r'(?i)usage'
    elif kind=='integration' or c['id']=='WEB-SpiceQL':
        cmd=[str(BIN/'python.exe'),'-I','-B','-X','utf8','-u',str(HERE/'components.py'),'web' if kind=='network' else app]
        limit=3600 if app=='equalizer' else 2700 if app in ('segments','download','bindings') else 900 if app in ('unicode','filesystem','jpeg') else 300
    else:raise ValueError(c['id'])
    info=run_process(cmd,folder,env,limit)
    text=info.pop('text')
    log.write_text(text[-100000:],encoding='utf8')
    r.update(info)
    ok=info['exit']==valid_rc and bool(text.strip())
    if marker:ok=ok and bool(re.search(marker,text,re.I))
    if kind=='window':
        found=re.search(r'^ISIS_VISIBLE_WINDOWS=(.*)$',text,re.M)
        windows=json.loads(found[1]) if found else []
        r['windows']=windows
        if app=='qview':ok=ok and 'QVIEW_CUBE_OPENED' in text and 'QVIEW_EVENT_LOOP' in text
        ok=ok and any(x['width']>120 and x['height']>80 and 'message' not in x for x in windows) and not any('message' in x for x in windows)
    if kind=='integration' or c['id']=='WEB-SpiceQL':
        found=re.search(r'^ISIS_COMPONENT=(.*)$',text,re.M)
        ok=ok and bool(found)
        if found:r['details']=json.loads(found[1])
    if '**ERROR**' in text or '**PROGRAMMER ERROR**' in text or 'Traceback (most recent call last)' in text:ok=False
    r.update(status='PASS' if ok else 'FAIL',checks=1+int(bool(marker)))
    if not ok:
        r['reason']=f'{app} exit {info["exit"]}' if info['exit']!=valid_rc else 'Expected output not observed'
        r['detail']=text[-1600:]
    if ok and c['id']=='CHECK-download' and plan.get('download_filters'):
        from download_trials import validate as check_download
        check_download(r['details']['filters'],plan.get('download_api',False))
    if ok and c['id']=='CHECK-bindings' and plan.get('binding_checks'):
        from binding_trials import validate as check_bindings
        check_bindings(r['details']['native'])
    if ok and c['id'] in ('CHECK-jpeg','CHECK-equalizer'):
        from image_exercises import validate as check_images
        if not r['details']['comparison']['ok']:
            r.update(status='REVIEW',reason='Different image measurements',detail=str(r['details']['comparison']))
        check_images(plan,r)
    if kind=='interface':
        from help_parameters import measure as check_parameters
        check_parameters(plan,r,text)
        from form_checks import run as check_form
        check_form(plan,r,cmd[0],folder,env,log)
    return r
def execute(c,folder,env,plan,log):
    from driver import process
    if c['kind']=='object-test':
        from class_trials import execute as class_trial
        response=class_trial(c,ROOT,folder,env,log,
                             date_control=c['id']=='OBJ-ProcessExportPds4' and
                             'science_checks' in plan.get('diagnosis',{}))
        if c['id']=='OBJ-ProcessExportPds4':
            import class_dates
            measure=class_dates.analyze(ROOT,{c['id']:response})
            if measure:response['details']['date_only']=measure
        if response.get('status')=='REVIEW' and c['app'] in ('DatabaseFactory','ImageOverlapSet','UpturnedEllipsoidTransverseAzimuthal'):
            import zipfile
            from geometry_review import explain_class
            with zipfile.ZipFile(ROOT/'validation/class-linux.zip') as bundle:
                host=json.loads(bundle.read(c['app']+'.json'))
            explain_class(c['app'],response,host['text'],log.read_text(encoding='utf8'))
        return response
    if 'steps' in c:
        # Test the real default with neither public nor internal overrides.
        # The independent comparison opts in only for its own child process.
        historical=c['app']=='hijitter' and 'pitch' in plan.get('diagnosis',{})
        if historical and any(k in env for k in ('ISIS_HIJITTER_PITCH','ISIS_APPJIT_RATE_FROM_HIJITTER')):
            raise ValueError('Unexpected pitch override in default workflow')
        row=process(c,folder,env,expected=c['reference'],save=log)
        if historical:
            row.update(pitch_mode='legacy',pitch_source='unset')
            if c['id'] in plan['review_ids'] and row['status'] in ('PASS','REVIEW'):
                text=(folder/'print.prt').read_text(encoding='utf8',errors='replace')
                if any(k in text for k in ('PitchRateUnit','PitchLinearCoefficient','PitchTimeScaleSeconds')):
                    raise ValueError('Default workflow unexpectedly used the rate correction')
                if len(re.findall(r'^[ \t]*PITCHRATE[ \t]*=',text,re.M))!=1:
                    raise ValueError('Missing PITCHRATE from the default workflow')
                row['pitch_log']='original'
        from field_checks import evaluate as measure_fields
        measure_fields(plan,row,folder)
        if c['id'] in plan.get('message_cases',[]) and log.is_file():
            from official_report import messages
            row['message_log']=messages(log.read_text(encoding='utf8'))
        ancillary=plan.get('text_products',{}).get(c['id'])
        if ancillary and row['status'] in ('PASS','REVIEW'):
            from public_text import evaluate as measure_text
            measure_text(ROOT,c,ancillary,row,folder,env,log)
        products=plan.get('published',{}).get(c['id'])
        if products and row['status'] in ('PASS','REVIEW'):
            from public_images import evaluate
            evaluate(c,row,products,folder,ROOT/'validation/pixels',env,log)
            failed=[k for k,v in row['published'].items() if v['cubediff']['status'] in ('ERROR','NO_RESULT')]
            if failed:
                row.update(workflow_status=row['status'],status='FAIL',reason='Supplementary cubediff failed for '+failed[0])
        extra=plan.get('file_references',{}).get(c['id'])
        if extra and row['status'] in ('PASS','REVIEW'):
            from file_outputs import evaluate as evaluate_files
            evaluate_files(extra,row,folder,env,log,ROOT/'validation/outputs.zip')
        if row['status'] in ('PASS','REVIEW') and ('themis_radii'in plan or 'minnaert'in plan):
            from numerical_report import extract,validate
            extract(plan,c['id'],row,folder)
            validate(plan,c['id'],row)
        if c['id']=='S-CTX-P01-chain' and row['status'] in ('PASS','REVIEW'):
            from ctx_check import evaluate as ctx_measure
            ctx_measure(ROOT,folder,log,env,plan,row)
        if c['id']=='S-mro-catalog' and row['status']=='PASS':
            from catalog_check import verify
            try:
                info=verify(folder/'index.db',env['ISISDATA'])
                row['details']=info
                if 'ck_table' in c and info!=c['ck_table']:
                    raise ValueError('Inconsistent with the independent NAIF segment windows')
                row['checks']+=len(info['dependencies'])+3*len(info['coverage'])
            except (OSError,ValueError) as exc:
                row.update(status='REVIEW',reason='MRO selection values: '+str(exc)[:450])
        return row
    if c['id'] in ('WEB-loopback','WEB-USGS','WEB-Terrain'):
        from spice_service import roundtrip
        if c['id']=='WEB-Terrain':
            from remote_dem import terrain
            res=terrain(folder,env,plan['ground'][c['id']])
        else:res=roundtrip(folder,env,c['id']=='WEB-USGS',plan['ground'][c['id']])
        from field_checks import evaluate as measure_fields
        measure_fields(plan,res,folder)
        log.write_text(json.dumps(res,ensure_ascii=False,indent=1),encoding='utf8')
        for v in res.values():
            if isinstance(v,dict) and 'text' in v:v['text']=v['text'][-750:]
        return res
    return localtest(c,folder,env,plan,log)
def writejson(p,obj):
    tmp=p.with_suffix('.writing')
    tmp.write_text(json.dumps(obj,ensure_ascii=False,allow_nan=False,indent=1)+'\n',encoding='utf8')
    os.replace(tmp,p)
def main():
    parser=argparse.ArgumentParser()
    parser.add_argument('--cassis-check',action='store_true',help='Also run the full-suite CaSSIS check with a subset')
    parser.add_argument('--offline',action='store_true')
    parser.add_argument('--allow-sleep',action='store_true',help='Do not refresh the Windows idle sleep timer on AC power')
    parser.add_argument('--resume',action='store_true',help='Reuse checked passes from the previous matching run')
    gui=parser.add_mutually_exclusive_group()
    gui.add_argument('--headless',action='store_true')
    gui.add_argument('--windows-gui',action='store_true',help='Force Qt windows backend for a Wine display preflight')
    parser.add_argument('--jobs',type=int,default=min(4,max(1,(os.cpu_count() or 2)//3)))
    parser.add_argument('--large-jobs',type=int,choices=(1,2,3),help='Concurrency for large images (default: automatic)')
    parser.add_argument('--include',default='.*')
    parser.add_argument('--ids',help='UTF-8 text file of IDs for a diagnostic rerun')
    parser.add_argument('--results',type=Path,default=ROOT/'results')
    parser.add_argument('--keep-logs',action='store_true')
    parser.add_argument('--keep-work',action='store_true',help='Retain working files for a filtered diagnostic run')
    opt=parser.parse_args()
    os.environ.pop('ISIS_STABLE_WARP',None)
    os.environ.pop('ISIS_MOC_EDGE',None)
    machine=platform_name()
    ctypes.windll.kernel32.SetErrorMode(0x8003)
    ctypes.windll.kernel32.SetDllDirectoryW('')
    if machine.startswith('Wine') and not opt.windows_gui:opt.headless=True
    opt.jobs=max(1,min(6,opt.jobs))
    now=datetime.datetime.now(datetime.timezone.utc)
    ident=now.strftime('%Y%m%d-%H%M%SZ-')+secrets.token_hex(4)
    dest=opt.results.resolve()/ident
    logs=dest/'logs'
    logs.mkdir(exist_ok=False,parents=True)
    start=time.monotonic()
    meta={'id':ident,'platform':machine,'started':now.isoformat(),'finished':False,
          'offline':opt.offline,'headless':opt.headless,'jobs':opt.jobs,'selected':0}
    writejson(dest/'run.json',meta)
    # Preserve the previous pointer if selecting or validating the plan fails.
    try:
        print('ISIS Windows native tests  | ',machine,' | ',ident,flush=True)
        print('Report directory:',dest,flush=True)
        keep_awake=machine.startswith('Windows ') and not opt.allow_sleep
        if keep_awake:
            print('On AC power the test runner periodically refreshes the system idle sleep timer.',flush=True)
            on_ac_keep_awake()
        plan,plan_hash=readplan(ROOT)
        all_cases=inventory(plan)
        ids=None if not opt.ids else set(Path(opt.ids).read_text(encoding='utf-8-sig').splitlines())
        items=[c for c in all_cases if re.search(opt.include,c['id']) and (ids is None or c['id'] in ids)]
        if not items:raise RuntimeError('No cases selected')
        if opt.ids and ids!=set(c['id'] for c in items):
            raise ValueError('Some requested case IDs are unknown or excluded')
        pairs=plan.get('warp_review',{}).get('controls',{})
        if opt.keep_work and len(items)>25:raise ValueError('Narrow --keep-work to at most 25 tests using --include or --ids')
        from package_identity import identity
        release=identity(ROOT,plan_hash,show=True,resuming=opt.resume,progress=on_ac_keep_awake if keep_awake else None)
        meta.update(total=len(all_cases),selected=len(items),full=len(items)==len(all_cases),
                    release=release,plan_sha256=plan_hash,tests=[c['id'] for c in items])
        if 'baseline_ids' in plan:
            meta['moc_edge_default']=True
            print('MOC edge recovery enabled. Progress uses historical checks. Final decisions use the current baselines.',flush=True)
        prior={}
        if opt.resume:
            from resume import previous
            try:
                name,prior=previous(dest.parent,machine,items,meta,plan)
            except Exception:
                print('Could not resume. Use Run-All.cmd or Run-Offline.cmd to start a new run.',flush=True)
                raise
            opt.offline=meta['offline']
            import watchdog
            if plan.get('ring_watchdog') and watchdog.GROUP in prior:
                shutil.copyfile(dest.parent/name/'logs'/watchdog.LOG,logs/watchdog.LOG)
            meta.update(resumed_from=name,reused=len(prior),reused_ids=sorted(prior))
            print('Resuming from',name,'Verified prior passes:',len(prior),flush=True)
        writejson(dest/'run.json',meta)
        pointer=dest.parent/('LATEST-'+ident+'.writing')
        pointer.write_text(ident+'\n',encoding='ascii')
        os.replace(pointer,dest.parent/'LATEST.txt')
        if not opt.offline and any(c['kind']=='network' for c in items):print('Live checks use the public CTX test label, an MRO orbit interval, and Mars terrain requests to USGS.',flush=True)
        print('Cases:',len(items),' Workers:',opt.jobs,' Close no windows during GUI checks.',flush=True)
        if plan.get('terrain_controls',{}).get('warp_default')=='extended':
            meta['warp_default']='extended'
            meta['warp_double_controls']=[c['id'] for c in items if c.get('stable_warp') and c.get('paired_with')]
            if meta['full'] or opt.cassis_check or ('warp_review' in plan and 'CPP-TgoCassisModuleTests' in meta['tests']):
                from default_warp import capture
                meta['cassis_default']=capture(ROOT,dest,release)
                print('Supplemental CaSSIS check',meta['cassis_default'],'| Continuing with the selected tests.',flush=True)
            writejson(dest/'run.json',meta)
        records=[]
        lock=threading.Lock()
        with tempfile.TemporaryDirectory(prefix='is-',ignore_cleanup_errors=True) as area, \
             (dest/'results.jsonl').open('x',encoding='utf8',newline='\n') as output, \
             (dest/'results.csv').open('x',encoding='utf-8-sig',newline='') as table:
            parent=Path(area).resolve()
            free=shutil.disk_usage(parent).free
            from run_report import heavy_jobs
            large=heavy_jobs(parent,opt.jobs,opt.large_jobs)
            # Describe the path exercised without disclosing the user name.
            meta.update(large_jobs=large,work_profile={
                'non_ascii':not str(parent).isascii(),'space':' ' in str(parent),
                'separate_drive':parent.drive.casefold()!=ROOT.drive.casefold(),
                'kit_at_drive_root':ROOT.parent==Path(ROOT.anchor)})
            print('Local temp free:',free//2**30,'GiB | Large workflows in parallel:',large,flush=True)
            os.environ.update(environment(parent,opt.headless))
            dll_directory=os.add_dll_directory(str(BIN))
            from driver import process
            writer=csv.writer(table)
            writer.writerow(['case','application','type','status','seconds','checks','reason'])
            def record(result):
                with lock:
                    row=dict(result)
                    row['digest']=signature(result)
                    output.write(json.dumps(row,ensure_ascii=False,allow_nan=False)+'\n')
                    output.flush()
                    records.append(result)
                    i=len(records)
                    writer.writerow([result.get(k,'') for k in ('id','app','kind','status','seconds','checks','reason')])
                    table.flush()
                    if i%20==0 or i==len(items) or result['status']!='PASS':
                        print(f'[{i}/{len(items)}]',result['id'],result['status'],result.get('reason','')[:115],flush=True)
                    if i%50==0:os.fsync(output.fileno())
            cpp_lane=threading.local()
            def worker(c):
                begun=time.monotonic()
                result=summaryitem(c)
                try:
                    if opt.offline and c['kind']=='network':
                        result.update(status='SKIP',reason='Offline run')
                    else:
                        with tempfile.TemporaryDirectory(dir=parent,prefix='t-',ignore_cleanup_errors=True) as d:
                            folder=Path(d)
                            logfile=folder.parent/(c['id']+'.log')
                            env=environment(folder,opt.headless)
                            try:
                                if c['kind']=='upstream-cpp':
                                    from cpp_trials import Workspace,run_group
                                    from cpp_records import verify
                                    if not hasattr(cpp_lane,'files'):
                                        cpp_lane.files=Workspace(parent,ROOT/'validation/cpp-data.zip')
                                    env['QT_QPA_PLATFORM']='offscreen'
                                    result.update(run_group(ROOT/'validation/isis-tests.exe',cpp_lane.files,env,
                                        ROOT/'etc/SpiceQL/spiceqldb.hdf',c['group'],c['ids'],logfile,c['timeout']))
                                    if result['status']!='FAIL':
                                        verify(c,result)
                                        from geometry_review import annotate
                                        annotate(result,cpp_lane.files.base/'actual.json')
                                        import watchdog
                                        watchdog.record(plan,result,logfile)
                                    elif plan.get('isolate_crashes'):
                                        import crash_diagnostics as isolate
                                        if isolate.needed(c,result):
                                            shutil.copyfile(logfile,logs/logfile.name)
                                            result['isolated']=isolate.run(ROOT,c,folder,env,logs)
                                            isolate.validate(c,result,logs)
                                else:
                                    trace=c['id'] in ('T-hijitter-withCrop','W-T-hijitter-withCrop','R-hijitter-default')
                                    if trace:env['ISIS_HIJITTER_KEEP_FIRST_PASS']='1'
                                    result.update(execute(c,folder,env,plan,logfile))
                                    if c['id'] in pairs and result['status'] in ('PASS','REVIEW'):
                                        try:
                                            from warp_review import capture as capture_warp
                                            capture_warp(c,folder,env,result,logs)
                                        except Exception as exc:
                                            result['warp_error']=type(exc).__name__+' '+str(exc)[:300]
                                    if trace:
                                        try:
                                            from hirise_trace import capture
                                            result['registration']=capture(folder)
                                        except Exception as exc:
                                            result['registration']={'error':str(exc)[:500]}
                                if plan.get('precision') and c['id'] in plan['review_ids']:
                                    try:
                                        import precision_review
                                        precision_review.capture(ROOT,folder,env,plan,result)
                                    except Exception as exc:
                                        result['precision_error']=type(exc).__name__+' '+str(exc)[:500]
                                    if plan.get('diagnosis'):
                                        try:
                                            import diagnostic_probes
                                            diagnostic_probes.capture(ROOT,folder,env,plan,result)
                                            if 'science_checks' in plan['diagnosis'] and c['kind']=='upstream-cpp':
                                                import science_review
                                                science_review.capture(ROOT,folder,env,plan,result,logs,c['timeout'])
                                        except Exception as exc:
                                            result['diagnosis_error']=type(exc).__name__+' '+str(exc)[:500]
                                if 'terrain_controls' in plan:
                                    import terrain_review
                                    if c['id'] in terrain_review.IDS:
                                        try:
                                            terrain_review.capture(ROOT,folder,env,plan,result,logs,c.get('timeout',1800))
                                        except Exception as exc:
                                            result['terrain_error']=type(exc).__name__+' '+str(exc)[:300]
                                if c['id'] in plan.get('moc_default',{}) and result['status'] in ('PASS','REVIEW'):
                                    try:
                                        import moc_default
                                        moc_default.capture(ROOT,folder,plan,result,logs.parent)
                                    except Exception as exc:
                                        result['moc_error']=type(exc).__name__+' '+str(exc)[:300]
                            finally:
                                if opt.keep_work:
                                    src=cpp_lane.files.base if c['kind']=='upstream-cpp' and hasattr(cpp_lane,'files') else folder
                                    shutil.copytree(src,dest/'artifacts'/c['id'])
                            if logfile.is_file() and (opt.keep_logs or result['status']!='PASS' or
                                    c['id'] in plan.get('baseline_ids',[]) or
                                    c['kind'] in ('window','network','loopback','integration') or
                                    c['id'] in ('CPP-FunctionalTestsRingscam2map','OBJ-ApolloMetricCamera')):
                                shutil.copyfile(logfile,logs/logfile.name)
                except Exception as exc:
                    report=traceback.format_exc()
                    (logs/(c['id']+'.error.log')).write_text(report,encoding='utf8')
                    result.update(status='FAIL',reason=type(exc).__name__+': '+str(exc)[:320],detail=report[-1500:])
                result['seconds']=round(time.monotonic()-begun,3)
                record(result)
            def phase(c):
                if c['kind'] in ('interface','decompressor'):return 0
                if c['kind']=='window':return 1
                if c['kind'] in ('script','integration','plugin-api'):return 2
                if c['kind'] in ('upstream-cpp','object-test'):return 5
                if c['kind'] in ('network','loopback'):return 6
                if c.get('timeout',150)>300 or c['app'] in ('jigsaw','apollopaninit','autoseed','findfeatures'):return 4
                return 3
            for c in items:
                if c['id'] in prior:record(prior[c['id']])
            next_awake=0.0
            for i in range(7):
                todo=[c for c in items if phase(c)==i and c['id'] not in prior]
                if i in (3,4,5):todo.sort(key=lambda c:-(c.get('linux_seconds') or 0))
                if not todo:continue
                print(('Interfaces','Windows','Native libraries and Python','Image processing','Large workflows','Upstream C++ tests','SPICE services')[i],len(todo),flush=True)
                jobs=1 if i in (1,6) else large if i in (4,5) else min(2,opt.jobs) if i==2 else opt.jobs
                with concurrent.futures.ThreadPoolExecutor(jobs) as pool:
                    pending={pool.submit(worker,c):c['id'] for c in todo}
                    while pending:
                        if keep_awake and time.monotonic()>=next_awake:
                            on_ac_keep_awake()
                            next_awake=time.monotonic()+35
                        done,_=concurrent.futures.wait(pending,timeout=45)
                        for task in done:
                            task.result()
                            pending.pop(task)
                        if pending:
                            names=', '.join(case for future,case in pending.items() if future.running())
                            print(f'[{len(records)}/{len(items)}] Still running  '+names,flush=True)
            os.fsync(output.fileno())
        counts=collections.Counter(x['status'] for x in records)
        failures=[x['id'] for x in records if x['status']!='PASS']
        (dest/'attention.txt').write_text('\n'.join(failures)+'\n',encoding='utf8')
        meta.update(finished=len(records)==len(items),completed=len(records),counts=dict(counts),pixels=pixel_summary(records),
                    seconds=round(time.monotonic()-start,3),checks=sum(x.get('checks',0) for x in records))
        if plan.get('cpp'):
            from cpp_records import summary
            meta['cpp']=summary(plan,records)
            print('Upstream C++ tests',meta['cpp']['counts'],'not run',len(meta['cpp']['pending']),
                  'disabled by upstream',len(meta['cpp']['disabled']),flush=True)
        from application_report import save as save_commands
        meta['command_report']=save_commands(dest,plan,records)
        if plan.get('official_products'):
            from official_report import save as save_products
            meta['official_files']=save_products(dest,plan,records)
            print('Public file ledger',meta['official_files']['counts'],flush=True)
        if plan.get('text_products'):
            from public_text import save as text_report
            meta['public_text']=text_report(dest,plan,records)
            print('Additional public checks',meta['public_text']['methods'],flush=True)
        if 'minnaert'in plan or 'themis_radii'in plan:
            if plan.get('help_parameters'):
                from help_parameters import save as save_parameters
                meta['help_parameters']=save_parameters(dest,plan,records)
            if plan.get('forms'):
                from form_checks import save as save_forms
                meta['forms']=save_forms(dest,plan,records)
            from numerical_report import save as save_numerics
            meta['numerics']=save_numerics(dest,plan,records)
        if plan.get('field_checks'):
            from retest_report import save as save_retest
            meta['retest']=save_retest(dest,plan,records)
        if plan.get('navigation_report'):
            from navigation_report import analyze as navigation,save as save_navigation
            meta['navigation']=navigation(plan,{r['id']:r for r in records})
            save_navigation(dest,meta['navigation'])
        if plan.get('file_references'):
            from file_outputs import save as file_report
            meta['file_outputs']=file_report(dest,plan,records)
            print('Output checks',meta['file_outputs']['counts'],flush=True)
        if plan.get('published'):
            from public_images import save as save_published
            meta['public_images']=save_published(dest,plan,records)
            print('Published cube comparisons (supplemental)',meta['public_images']['counts'],flush=True)
        if plan.get('precision'):
            from precision_review import table as precision_table
            notes,sheet=precision_table(plan,records)
            if notes or set(pairs).intersection(meta['tests']):
                meta['precision_notes']=notes
                (dest/'precision.tsv').write_bytes(sheet)
                if plan.get('diagnosis'):
                    from diagnosis import evaluate
                    extra,sheet=evaluate(plan,records)
                    meta['diagnosis']=extra
                    (dest/'diagnosis.tsv').write_bytes(sheet)
                    print('Independent controls',extra['counts'],'| See diagnosis.tsv',flush=True)
        writejson(dest/'run.json',meta)
        terrain_rows={}
        if 'terrain_controls' in plan:
            import terrain_review
            extra=terrain_review.save(ROOT,plan,items,records,dest,terrain_rows)
            if extra:
                meta['terrain']=extra
                writejson(dest/'run.json',meta)
                print('Terrain and memory controls',extra,'| See terrain.tsv',flush=True)
        if 'warp_review' in plan:
            from warp_review import report
            review,sheet=report(plan,meta['tests'],records,dest,meta.get('diagnosis',{}).get('rows',{}),terrain_rows)
            if review:
                meta['review29']=review
                (dest/'review-29.tsv').write_bytes(sheet)
                writejson(dest/'run.json',meta)
                print('Independent review',review,'| See review-29.tsv',flush=True)
        if 'baseline_ids' in plan:
            import current_baseline
            counts=current_baseline.save(ROOT,plan,meta,records,dest)
            writejson(dest/'run.json',meta)
            print('Historical checks',meta['historical_counts'],'| Current results in baseline.tsv',flush=True)
        writejson(dest/'summary.json',{k:v for k,v in meta.items() if k!='tests'})
        from run_report import write as write_summary
        write_summary(dest,meta,records)
        print('Historical raster checks',meta['pixels'],flush=True)
        print('FINISHED',len(records),'/',len(items),dict(counts),flush=True)
        print('Results saved to',dest,flush=True)
        return int(counts.get('FAIL',0)>0 or counts.get('REVIEW',0)>0 or
                   meta.get('cassis_default',{}).get('status','MATCH')!='MATCH' or
                   bool(meta.get('terrain',{}).get('CHECK',0)) or
                   bool(meta.get('review29',{}).get('CHECK',0)) or
                   bool(meta.get('diagnosis',{}).get('counts',{}).get('CHECK',0)))
    except BaseException:
        (dest/'fatal.log').write_text(traceback.format_exc(),encoding='utf8')
        raise
if __name__=='__main__':sys.exit(main())
