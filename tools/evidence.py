"""Bind portable diagnostic and build evidence to one final Wine preflight."""
from pathlib import Path
import argparse,collections,hashlib,json,re,shutil,sys,zipfile
from layout import a,build,w,out,linux as linux_prefix
sys.path.insert(0,str(a/'tests'))
from inventory import signature,readplan,inventory
from package_identity import filehash,runtime_digest
from review import readrun
from cpp_records import build_profile

def get(path):return json.loads(path.read_bytes())
def clean(value):
    if isinstance(value,dict):return {k:clean(v) for k,v in value.items()}
    if isinstance(value,list):return [clean(v)for v in value]
    if not isinstance(value,str):return value
    s=value.replace('\\','/')
    for name,tag in ((w,'@development@'),(Path.home(),'@home@')):
        s=s.replace(str(name),tag)
    s=re.sub(r'(?i)[A-Z]:/users/[^/\s]+','@profile@',s)
    return re.sub(r'/tmp/qt-[^/\s]+','@scratch@',s)

def put(path,value):
    data=(json.dumps(clean(value),ensure_ascii=False,allow_nan=False,indent=1)+'\n').encode('utf8')
    if (str(Path.home())+'/').encode()in data or re.search(rb'(?i)[a-z]:/users/',data):raise ValueError('Local path in '+str(path))
    path.write_bytes(data)

def disabled(kit,plan,left,right):
    cpp=plan['cpp']
    expected=cpp['disabled']
    if len(expected)!=4:raise ValueError('Upstream disabled test count changed')
    base={'linux':cpp['reference'],
          'wine':build_profile(kit,kit/'validation/isis-tests.exe',kit/'bin/isis.dll',kit/'validation/cpp-data.zip')}
    result={}
    for platform,path in (('linux',left),('wine',right)):
        profile=get(path/'build.json')
        if profile!=dict(base[platform],diagnostic='upstream disabled only'):
            raise ValueError('Different build used for '+platform+' disabled tests')
        if get(path/'inventory.json')!=cpp['groups']:raise ValueError('Different test inventory')
        rows={}
        for group,keys in cpp['groups'].items():
            ids=[k for k in keys if k in expected]
            if not ids:continue
            row=get(path/(group+'.group.json'))
            if row['key']!=signature([profile,group,ids]) or set(row['cpp'])!=set(ids):
                raise ValueError('Incomplete diagnostic '+group)
            for key in ids:
                verdict=row['cpp'][key]
                if verdict not in ('PASS','FAIL','SKIP'):raise ValueError('Disabled test did not run')
                rows[key]=dict(status=verdict,issue=row['issues'].get(key,''),group=group,seconds=row['seconds'])
        if sorted(rows)!=expected:raise ValueError('Missing disabled tests')
        result[platform]=rows
    output=clean(result)
    output['scope']='Forced execution of tests disabled upstream, kept separate from all regular counts. Wine is not a Windows boot.'
    output['same_status']=[name for name in expected if output['linux'][name]['status']==output['wine'][name]['status']]
    output['same_message']=[name for name in expected if output['linux'][name]['issue']==output['wine'][name]['issue']]
    return output

def wine(root,results):
    release=get(root/'release.json')
    plan,digest=readplan(root)
    if release['plan_sha256']!=digest:raise ValueError('Plan differs from release')
    latest=(results/'LATEST.txt').read_text().strip()
    if not re.fullmatch(r'\d{8}-\d{6}Z-[a-f0-9]{8}',latest):raise ValueError('Invalid batch')
    run=results/latest
    meta=get(run/'run.json')
    summary=readrun(run,plan,digest,release['id'],kit=root)
    if (summary['consistency'] or not summary['finished'] or summary['missing'] or summary['resumed_from'] or
        not summary['platform'].startswith('Wine ') or summary['offline'] or meta.get('headless') or
        summary['reported']!=release['test_count'] or summary['reused_ids']):
        raise ValueError('An independent full GUI and online Wine run is required: '+str(summary['consistency'])[:300])
    rows={}
    with (run/'results.jsonl').open(encoding='utf8') as journal:
        for line in journal:
            row=json.loads(line)
            key=row['id']
            if key in rows:raise ValueError('Duplicate key')
            item={f:row[f]for f in ('status','kind','app','checks','seconds','exit','reason','differences',
                'form','help_status','help_parameters','pixels','published','file_outputs','public_text','message_log','diagnostic_values','ctx_radiometry','workflow_status','original_status','dem_pair','cpp','issues','windows','scenes','project','radius_check_m','details',
                'remote_geotiff','spiceserver','spiceinit','campt','ground','reply_size') if f in row}
            if row['status']!='PASS' and row.get('detail'):item['detail']=str(row['detail'])[-1200:]
            # Keep exactly the raw fields that retest.tsv must reconstruct.
            # Avoid copying entire products, scratch paths or science images.
            from retest_report import JITTER
            from field_checks import CTX,RING,THEMIS,TABLE
            if 'field_check' in row:item['field_check']=row['field_check']
            if 'isolated' in row:
                item.update(ids=row['ids'],isolated=row['isolated'])
            if row['status'] in ('PASS','REVIEW') and 'observed' in row:
                files=row['observed']['files']
                if key in JITTER:
                    item['observed']={'files':{'output/cktable.csv':{'pointing':files['output/cktable.csv']['pointing']}}}
                elif key==RING:
                    item['observed']={'files':{TABLE:{'content':{'text_sha256':files[TABLE]['content']['text_sha256']}}}}
                elif key in CTX or key==THEMIS:
                    name=CTX.get(key,'location.pvl')
                    item['observed']={'files':{name:{'numbers':files[name]['numbers']}}}
            if 'steps' in row:item['steps']=[{k:s[k]for k in ('tool','seconds','exit') if k in s}for s in row['steps']]
            rows[key]=item
    if set(rows)!={c['id']for c in inventory(plan)}:raise ValueError('Incomplete preflight')
    summary.update(scope='Single Wine preflight of the Windows binaries on Linux. Windows hardware acceptance remains separate.',
            seconds=meta['seconds'],checks=meta['checks'],jobs=meta['jobs'],large_jobs=meta['large_jobs'],
            command_report=meta['command_report'],plan_sha256=digest,journal_sha256=filehash(run/'results.jsonl'))
    return summary,rows

def sdk(kit,report,archive):
    info=get(report)
    if info.get('status')!='PASS' or info['differences'] or info['checks']<115 or not info['platform'].startswith('Wine '):
        raise ValueError('Incomplete SDK example checks')
    if info['library']!=filehash(kit/'bin/isis.dll') or info['camera'].get('Source')!='ale':
        raise ValueError('Wrong SDK library or kernel source')
    if [c['app'] for c in info['commands']]!=['stats','spiceinit','campt']:raise ValueError('Missing SDK fixture')
    for obj in info['commands']:
        if obj['exit'] or obj['sha256']!=filehash(report.parent/(obj['app']+'.exe')):raise ValueError(obj)
    src=report.parent.parent
    with zipfile.ZipFile(archive)as z:
        if z.testzip():raise ValueError('Damaged SDK')
        for name in ('Build-Examples.cmd','Check-Examples.cmd','check_examples.py','compile.rsp','link.rsp','sdk-info.json',
                     'examples/stats.cpp','examples/spiceinit.cpp','examples/campt.cpp','lib/win_main.o','lib/libisis.dll.a'):
            if z.read('ISIS-GCC/'+name)!=(src/name).read_bytes():raise ValueError('SDK content mismatch '+name)
        info['archive_files']=len(z.namelist())
    from sdk_proof import collect as application_checks
    info['application_build']=application_checks(kit,src,archive)
    info.update(archive_sha256=filehash(archive),scope='Windows GCC entry points linked against the same Clang-built C++ DLL, checked under Wine.')
    return info

def shadow(kit,rows,folder):
    """Validate the original assertions against a second Linux sampling path."""
    plan=get(kit/'tests/plan.json')
    tests=plan['cpp']
    reference=get(folder/'build.json')
    profile=build_profile(kit,build/'gtest/host/full/shadow-control',linux_prefix/'lib/libisis.so',kit/'validation/cpp-data.zip')
    if reference!=profile or {**profile,'runner':tests['reference']['runner']}!=tests['reference']:
        raise ValueError('Shadow comparison input drift')
    group='FunctionalTestsShadow'
    key='DemCube.FunctionalTestShadowTime'
    control=get(folder/(group+'.group.json'))
    if (control['ids']!=tests['groups'][group] or control['key']!=signature([profile,group,control['ids']])
        or set(control['cpp'])!=set(control['ids']) or set(control['issues'])!={key}):
        raise ValueError('Incomplete Linux control of shadow ray intersections')
    actual=rows['CPP-'+group]
    other=control['issues'][key].replace('\\','/')
    observed=actual.get('issues',{}).get(key,'').replace('\\','/')
    count=next(c['reference']['stdout']['numbers']['numraydemintersections'] for c in plan['cases'] if c['id']=='S-terrain-shadow')
    if f'evaluates to {int(count)},' not in other:raise ValueError('Ray count does not match the workflow')
    return dict(test=key,stock_linux=tests['linux'][key],linux_without_cache=control['cpp'][key],
        wine=actual.get('cpp',{}).get(key,'INCOMPLETE'),control_runner=profile['runner'],linux_diagnostic=other,
        same_diagnostic=other==observed,intersections=int(count),all_six=control['cpp'],
        method='Original upstream assertions with only the overlapping ray portal cache bypassed on Linux. The Windows port reads the DEM if the 2 by 2 portal crosses the cache boundary.',
        workflows={c['id']:{'status':rows[c['id']]['status'],'pixels':rows[c['id']].get('pixels',{})}
                for c in plan['cases'] if c.get('reference_fix')=='shadow'})

def data_controls(kit):
    """Record the data changes separately from Windows comparisons."""
    datasets=get(kit/'validation/science-data.json')
    linux=get(kit/'validation/linux-replay.json')
    plan=get(kit/'tests/plan.json')
    cases={c['id']:c for c in plan['cases']}
    cases.update({c['dem_pair']['id']:c['dem_pair'] for c in plan['cases'] if 'dem_pair'in c})
    lro=get(build/'inventory-check/control.json')
    if (lro['application_sha256']!=linux['inputs']['programs']['isisdataeval'] or
        cases[lro['id']]['reference']['files']['files.csv']['content']!=lro['current'] or
        len(lro['added'])!=7 or any(datasets[k]!=v for k,v in lro['added'].items())):
        raise ValueError('LRO disk inventory control changed')
    from refresh_inventory import measure
    files={k[5:]:v[0] for k,v in datasets.items() if k.startswith('data/lro/')}
    if (measure(files)!=lro['current'] or
        measure({k:v for k,v in files.items() if 'data/'+k not in lro['added']})!=lro['previous']):
        raise ValueError('LRO inventory is not explained by the seven orbit and index files')
    from catalog_check import verify,parse
    mro=get(build/'catalog-check/control.json')
    seeds=kit/'data/mro/kernels/ck'
    if (mro['application_sha256']!=linux['inputs']['programs']['kerneldbgen'] or
        mro['current']!=verify(seeds/'kernels.0002.db',kit/'data') or
        mro['previous']!=parse(seeds/'kernels.0001.db',kit/'data') or
        cases[mro['id']]['reference']['files']['index.db']['content']['blocks']['Selection']!=6):
        raise ValueError('MRO segment coverage from different input files')
    mercury=get(build/'mercury-check/mercury-control.json')
    c=cases[mercury['id']]
    src=c['inputs']['input/EW0217136166F.spiceinited.cub'].replace('@samples@/','samples/')
    if (mercury['application_sha256']!=linux['inputs']['programs']['mdiscal'] or
        datasets['data/'+mercury['dem']][1]!=mercury['dem_sha256'] or
        datasets[src][1]!=mercury['input_sha256'] or
        c['pixels'][mercury['image']]!=mercury['refreshed_output'] or
        len(mercury['unaffected'])!=9):
        raise ValueError('Mercury control from a different reference build')
    flight={}
    source,=[d for d in (build/'flight').iterdir() if (d/'prior').is_dir() and
             get(d/'profile.json')['etc/SpiceQL/spiceqldb.hdf']==linux['inputs']['spiceql']]
    profile=get(source/'profile.json')
    for key,sha in profile.items():
        if key.startswith('data/') and datasets[key][1]!=sha:raise ValueError('Unexpected orbit '+key)
        if key in ('libisis.so','hijitter','noproj') and sha!=linux['inputs']['programs'][key]:raise ValueError(key)
    if profile['libdem.so']!=linux['inputs']['alternate']['dem/libdem.so']:raise ValueError('DEM control drift')
    before='mro_psp6.bsp'
    after='mro_psp6_ssd_mro110c.bsp'
    for key,c in cases.items():
        if 'hijitter' not in key:continue
        current=source/key
        previous=source/'prior'
        old=get(previous/(key+'.json'))
        new=get(current/(key+'.json'))
        if old['case']!=new['case'] or new['pixels']!=c['pixels'] or set(old['pixels'])!=set(new['pixels']):
            raise ValueError('HiRISE workflow changed '+key)
        for d,orbit in ((current,after),(previous,before)):
            if orbit not in (d/(key+'.log')).read_text(errors='replace'):raise ValueError('Unexpected kernel '+key)
        flight[key]={k:dict(previous=old['pixels'][k],current=v,identical=old['pixels'][k]==v)
                     for k,v in new['pixels'].items()}
    if len(flight)!=6:raise ValueError('Need six independent HiRISE controls')
    return dict(lro=lro,mro=mro,mercury=mercury,hirise=dict(previous_selection=before,current_selection=after,
        inputs=profile,checks=flight,scope='Linux controls before and after updating the public kernel catalog. Superseded data are retained as metadata only.'))

def bind_rebuild(root,rebuild):
    # The install trees include two Python venv helper programs. The portable
    # runtime never creates a virtual environment, so distribution.py excludes
    # the scripts directory. Still verify these files in the build tree.
    permitted={'lib/python3.14/venv/scripts/nt/'+name for name in ('venvwlauncher.exe','venvlauncher.exe')}
    release=get(root/'release.json')
    native=set(get(root/'validation/native-imports.json')['graph'])
    files=rebuild['files']
    omitted=set(files)-native
    if (not native<=files.keys() or omitted-permitted or len(native)!=release['native_pe'] or
        len(files)!=rebuild['primary'] or len(files)!=rebuild['offline']):
        raise ValueError('Mismatch between native outputs and the release')
    for key,value in files.items():
        if ((key in omitted and (root/key).exists()) or filehash((out if key in omitted else root)/key)!=value['primary']
            or (value['primary']==value['offline'])!=value['exact']):
            raise ValueError('Stale PE comparison '+key)
    if sum(r['exact'] for r in files.values())!=rebuild['exact']:raise ValueError('Bad comparison totals')
    rebuild['release_files']=len(native)
    rebuild['release_exact']=sum(files[k]['exact'] for k in native)
    rebuild['build_only']=sorted(omitted)
    return rebuild

def assemble(args):
    root=args.kit.resolve(strict=True)
    release=get(root/'release.json')
    if runtime_digest(root)!=release['runtime_sha256']:raise ValueError('Runtime changed since preflight')
    dest=args.dest.resolve()
    if dest.is_relative_to(root):raise ValueError('Use an independent evidence path')
    dest.mkdir(parents=True,exist_ok=True)
    preflight,rows=wine(root,args.wine)
    put(dest/'wine-summary.json',preflight)
    from public_control import attach as public_products
    batch=args.wine/preflight['id']/'results.jsonl'
    with batch.open('rb')as lines:
        raw={row['id']:row for row in map(json.loads,lines)}
    if raw.keys()!=rows.keys() or filehash(batch)!=preflight['journal_sha256']:raise ValueError('Journal changed')
    public=public_products(root,args.public_area/'table.json',raw)
    suffix=args.supplement
    if not re.fullmatch(r'[0-9]+',suffix):raise ValueError('Invalid supplement identifier')
    from public_control import add_isis_comparison
    add_isis_comparison(public,root,build/('public-linux'+suffix),raw)
    put(dest/'public-products.json',public)
    put(dest/'wine-cases.json',dict(build=release['id'],run=preflight['id'],cases=rows))
    diag=disabled(root,get(root/'tests/plan.json'),args.linux_disabled,args.wine_disabled)
    put(dest/'disabled-diagnostics.json',diag)
    example=sdk(root,args.sdk,args.archives/'Win64-SDK.zip')
    put(dest/'gcc-examples.json',example)
    rebuild=get(args.rebuild)
    if (rebuild['applications']!=release['commands'] or rebuild.get('input_archive')!=filehash(args.archives/'Build-inputs.zip')
        or rebuild['missing'] or rebuild['extra'] or rebuild['symbol_differences']):raise ValueError('Recheck the independent toolchain build')
    from compare_builds import check_resources
    check_resources(root,rebuild['resources'])
    put(dest/'rebuild.json',bind_rebuild(root,rebuild))
    from reference_audit import audit as application_audit
    from mosaic_control import audit as grid_audit
    from distance_control import audit as distance_audit
    grid=grid_audit(root,args.controls)
    distance=distance_audit(root,args.controls,args.prior_kit)
    supplemental=application_audit(root)
    from pair_control import audit as paired_audit
    from extra_controls import download,recovery,barscale
    from attitude_control import audit as registration_audit
    pointing=registration_audit(root,build/('attitude'+suffix),raw['T-hijitter-withCrop'])
    paired=paired_audit(root,build/('pair'+suffix+'.json'),rows)
    recovered=recovery(root,build/('recovery-verified'+suffix+'.json'),w/'preflight'/('offline'+suffix),
                       w/'preflight'/('continued'+suffix))
    transfer='lsk'+suffix+'info'
    remote=download(root,build/transfer/'destination',w/'logs'/(transfer+'.log'))
    from windows_locale import audit as verify_locale
    locale_checks=verify_locale(root,w/'preflight'/('locale'+suffix))
    from python_upstream import verify as check_python
    from layout import src
    python_checks=check_python(root,src,build/('python-tests'+suffix)/'result.json')
    python_checks.update(scope='Separate upstream Python checks under Wine. Three tests use the supplied mock process, three check installation and help. Only the installed module path, pip entry point and script interpreter were adapted. No network or global pip installation.')
    from camera_roundoff import audit as closure_audit
    closure=closure_audit(root,build,suffix,raw)
    from cassis_grid import KEY as cassis_id,audit as cassis_audit
    cassis_grid=cassis_audit(root,build/('cassis-grid'+suffix+'.json'),raw[cassis_id])
    scales=barscale(root,args.barscale,supplemental)
    import radius_audit
    radius=radius_audit.check(root,args.radius,raw[radius_audit.rc.KEY],dest)
    radius_audit.verify(root,dest,raw[radius_audit.rc.KEY],radius)
    put(dest/'data-controls.json',dict(data_controls(root),barscale=scales,camstats=radius,shadow=shadow(root,rows,args.shadow_linux),camera_roundoff=closure,
                                    applications=supplemental,mosaic=grid,cassis_grid=cassis_grid,distance=distance,paired=paired,
                                    recovery=recovered,public_kernel=remote,registration=pointing,python_upstream=python_checks,locale=locale_checks))
    for name in ('measurements.json','camera-traces.zip'):
        shutil.copy2(build/'diagnostic-evidence'/name,dest/name)
    print('Build',release['id'],'preflight',preflight['counts'],'C++',preflight['cpp']['counts'],flush=True)
    print('GCC',example['checks'],'checks. Offline build',rebuild['exact'],'exact binary matches.',flush=True)

if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('kit',type=Path)
    parser.add_argument('dest',type=Path)
    parser.add_argument('--archives',type=Path,default=build/'source')
    parser.add_argument('--controls',type=Path,default=build,
                        help='Directory holding the grid and distance control results for this build')
    parser.add_argument('--public-area',type=Path,default=build/'public-truth',
                        help='Directory holding the independently verified public product table')
    for name in ('wine','linux-disabled','wine-disabled','shadow-linux','sdk','rebuild'):
        parser.add_argument('--'+name,type=Path,required=True)
    parser.add_argument('--barscale',type=Path,required=True,help='Prefix of the two independent barscale trials')
    parser.add_argument('--radius',type=Path,required=True,help='Raw camstats probes for the selected build')
    parser.add_argument('--prior-kit',type=Path,required=True,help='Uncached cnetstats comparison kit')
    parser.add_argument('--supplement',required=True,help='Numeric suffix for the separate diagnostic directories')
    assemble(parser.parse_args())
