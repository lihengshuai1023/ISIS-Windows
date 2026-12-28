"""Match all GCC command builds, startup checks and inputs to the delivered SDK archive."""
from pathlib import Path
import hashlib
import json
import sys
import zipfile

from layout import a, build
sys.path.insert(0,str(a/'tests'))
from inventory import inventory, readplan, signature, pixel_consistency, pixel_summary
from sdk_apps import TRIALS, driver
from package_identity import filehash
from import_audit import Image
import form_checks
import help_parameters


def get(file):
    return json.loads(file.read_bytes())


def profile(files):
    keys = ('build_apps.py','Build-Apps.cmd','sdk-info.json','compile.rsp','apps-link.rsp','apps-raw.rsp')
    names = sorted(name for name in files if name in keys or name.startswith(('lib/','ucrt64/','include/')))
    if not set(keys).issubset(names):
        raise ValueError('Missing SDK build rules')
    code = hashlib.sha256()
    for name in names:
        code.update((files[name]+'  '+name+'\n').encode('utf8'))
    return code.hexdigest()


def app_profile(files, name, recipe, stamp):
    body = json.dumps(recipe,sort_keys=True).encode('ascii')
    h = hashlib.sha256(stamp.encode('ascii')+b'\n'+body+b'\n')
    target = 'apps/'+name+'/'
    for key in sorted(k for k in files if k.startswith(target)):
        h.update((files[key]+'  '+key[len(target):]+'\n').encode('utf8'))
    return h.hexdigest()


def archive_inputs(archive, sdk):
    # Check every file, including the compiler and all dependent headers and
    # libraries. The application builds are made from a new extracted tree.
    files = {}
    with zipfile.ZipFile(archive) as z:
        for entry in z.infolist():
            path = entry.filename
            if not path.startswith('ISIS-GCC/'):
                raise ValueError('Unrecognized SDK path')
            key = path[len('ISIS-GCC/'):]
            if key in files or '\\' in key or any(s in ('','.','..') for s in key.split('/')):
                raise ValueError('Unexpected SDK file '+key)
            with z.open(entry) as data:
                files[key] = hashlib.file_digest(data,'sha256').hexdigest()
            if files[key] != filehash(sdk/key):
                raise ValueError('Extracted SDK input differs from the ZIP file '+key)
    for src in (a/'sdk').glob('*'):
        if src.is_file():
            content = src.read_text(encoding='utf8').replace('\n','\r\n')
            raw = content.encode('utf-8-sig' if src.suffix=='.txt' else 'utf8')
            if hashlib.sha256(raw).hexdigest()!=files.get(src.name):
                raise ValueError('SDK script changed since build '+src.name)
    return files


def validate_products(plan, summary, trials):
    """Retain the measurements and all comparisons separate from the main suite."""
    import ctx_check
    cases = {c['id']:c for c in plan['cases'] if c['id'] in TRIALS}
    measured = trials['results']
    if (set(cases)!=set(TRIALS) or len(cases)!=36 or trials['cases']!=list(TRIALS)
            or sorted(measured)!=sorted(cases) or trials['profile']!=summary['profile']
            or trials['library']!=summary['library'] or trials['plan']!=summary['plan']
            or trials['platform']!=summary['platform']):
        raise ValueError('GCC data trial scope changed')
    commands = set()
    steps = 0
    for key,case in cases.items():
        row = measured[key]
        required = [s[0] for s in case['steps'] if s[0] in plan['apps']]
        commands.update(required)
        steps += len(required)
        if (row['id']!=key or row['app']!=case['app'] or row['kind']!=case['kind']
                or row['status']!='PASS' or row.get('differences') or row['checks']<1
                or [s['tool'] for s in row['steps']]!=required or any(s['exit'] for s in row['steps'])
                or pixel_consistency(case.get('pixels',{}),row.get('pixels',{}))):
            raise ValueError('Unconfirmed GCC data trial '+key)
    if ctx_check.verify(plan,measured[ctx_check.KEY]):
        raise ValueError('CTX radiometric check failed')
    tally = pixel_summary(measured.values())
    modules = {plan['apps'][n]['module'] for n in commands}
    if (trials['programs']!={n:summary['records'][n]['sha256'] for n in commands}
            or trials['status']!='PASS' or trials['passed']!=len(cases) or tally!=trials['pixels']
            or (steps,len(commands),len(modules),tally['images'],tally['samples'])!=(48,44,34,51,92020635)):
        raise ValueError('Inconsistent GCC command or pixel counts')


def validate(kit, result):
    plan, tag = readplan(kit)
    apps = plan['apps']
    cases = {c['app']:c for c in inventory(plan) if c['id'].startswith('CLI-')}
    if (not result['platform'].startswith('Wine ') or set(result['records'])!=set(apps)
            or result['units']!=394 or len(apps)!=367 or result['library']!=filehash(kit/'bin/isis.dll')
            or result['plan']!=tag or result['passed']!=len(apps) or '16.2.0' not in result['compiler']):
        raise ValueError('GCC checks do not match the Windows release')
    records = []
    for name, entry in result['records'].items():
        expected = cases[name]
        rc = 1 if expected['kind']=='decompressor' else 0
        if (entry['app']!=name or entry['id']!=expected['id'] or entry['kind']!=expected['kind'] or
                entry['status']!='PASS' or entry['exit']!=rc or entry['checks']<1):
            raise ValueError('Invalid GCC startup result '+name)
        if entry['kind']=='window':
            if (not any(r['height']>80 and r['width']>120 for r in entry['windows'])
                    or any('message' in r for r in entry['windows'])):
                raise ValueError('Missing main window '+name)
        records.append(entry)
    if (form_checks.table(plan,records)[0]!=result['forms'] or
            help_parameters.table(plan,records)[0]!=result['parameters'] or
            result['forms']['counts']!={'PASS':len(plan['forms'])} or
            result['parameters']['parameters']!={'IDENTICAL':plan['help_parameters']['count']}):
        raise ValueError('Unexpected help text or Qt form coverage')
    validate_products(plan,result,result['products'])
    return result


def collect(kit, sdk, archive):
    files = archive_inputs(archive,sdk)
    stamp = profile(files)
    plan, tag = readplan(kit)
    apps = plan['apps']
    names = sorted(apps)
    info = get(sdk/'sdk-info.json')
    recipes = get(sdk/'apps.json')
    out = sdk/'out'
    summary = get(out/'build.json')
    run = get(out/'checks.json')
    if (info['commands']!=len(names) or sorted(recipes)!=names or summary['status']!='PASS'
            or summary['commands']!=names or sorted(summary['passed'])!=names or summary['failed']
            or summary['reused'] or run['status']!='PASS' or run['commands']!=names
            or run['profile']!=stamp or summary['profile']!=stamp or run['plan']!=tag
            or run['script']!=files['check_apps.py'] or run['library']!=info['isis.dll']
            or run['library']!=summary['library'] or run['library']!=filehash(kit/'bin/isis.dll')):
        raise ValueError('Unconfirmed GCC build or mismatched SDK')
    units = 0
    for name, recipe in recipes.items():
        meta = apps[name]
        root = build/'stage'/meta['path']
        if (recipe['path']!=meta['path']+'/main.cpp' or recipe['original']!=meta['source_sha256']
                or recipe['module']!=meta['module'] or 'main.cpp' not in recipe['units']):
            raise ValueError('GCC source inventory differs for '+name)
        units += len(recipe['units'])
        args = []
        objects = []
        for unit, digest in sorted(recipe['units'].items()):
            source = 'apps/'+name+'/'+unit
            if files[source]!=digest or filehash(root/unit)!=digest:
                raise ValueError('GCC application source mismatch '+source)
            obj = 'out/obj/'+name+'/'+Path(unit).stem+'.o'
            objects.append(obj)
            args.append(['@compile.rsp','-include','include/isis/precomp.h','-c',source,'-o',obj])
        args.append([*objects,'@'+recipe['link'],'-o','out/obj/'+name+'/'+name+'.exe'])
        file = out/'records'/(name+'.json')
        receipt = get(file)
        check = run['results'][name]
        binary = out/'apps'/(name+'.exe')
        if (receipt['name']!=name or receipt['profile']!=app_profile(files,name,recipe,stamp)
                or receipt['status']!='PASS' or receipt['steps']!=[dict(exit=0,args=k) for k in args]
                or receipt['sha256']!=filehash(binary) or receipt['bytes']!=binary.stat().st_size
                or receipt['log']!=filehash(out/'logs'/(name+'.log')) or check['sha256']!=receipt['sha256']
                or check['build']!=filehash(file) or check['log']!=filehash(out/'logs'/(name+'.test.log'))):
            raise ValueError('Unconfirmed compiler or startup record '+name)
        Image(binary)
    rows = list(run['results'].values())
    if (not form_checks.check(out,plan,rows,run['forms']) or
            not help_parameters.check(out,plan,rows,run['parameters'])):
        raise ValueError('Missing SDK parameter tables')
    trials = get(out/'products.json')
    if (trials['script']!=files['check_products.py'] or trials['driver']!=files['gcc_driver.py']
            or (sdk/'gcc_driver.py').read_text(encoding='utf8')!=driver()
            or get(sdk/'data-trials.json')!=list(TRIALS)):
        raise ValueError('Different SDK product runner')
    for key in TRIALS:
        if trials['results'][key]['log']!=filehash(out/'logs'/(key+'.product.log')):
            raise ValueError('GCC data log changed '+key)
    result = dict(products=trials,scope='Windows GCC entry points and private source files against the same Clang-built DLL. '
                        'Launch, parameter and offscreen Qt checks in Wine. Not full data workflows for every GCC EXE.',
                  compiler=summary['compiler'],platform=run['platform'],units=units,records=run['results'],
                  passed=run['passed'],library=run['library'],plan=tag,forms=run['forms'],parameters=run['parameters'],
                  profile=stamp,source=files['apps.json'],files=len(files),inputs=signature(files),
                  build=filehash(out/'build.json'),checks=filehash(out/'checks.json'))
    return validate(kit,result)
