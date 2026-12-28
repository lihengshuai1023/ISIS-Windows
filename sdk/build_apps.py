"""Rebuild any or all Windows ISIS application entry points against the matching UCRT DLL."""
from pathlib import Path
import argparse
import concurrent.futures
import hashlib
import json
import os
import re
import subprocess
import sys
import time

SDK = Path(__file__).resolve().parent
ROOT = Path(sys.executable).resolve().parents[1]
CXX = SDK/'ucrt64/bin/g++.exe'
OUT = SDK/'out'
PROGRAMS = OUT/'apps'
RESULTS = OUT/'records'
LOGS = OUT/'logs'


def digest(file):
    with file.open('rb') as stream:
        return hashlib.file_digest(stream, 'sha256').hexdigest()


def save(file, value):
    draft = file.with_suffix('.writing')
    draft.write_bytes((json.dumps(value, sort_keys=True, indent=1) + '\n').encode('utf8'))
    os.replace(draft, file)


def metadata():
    names = json.loads((SDK/'apps.json').read_bytes())
    info = json.loads((SDK/'sdk-info.json').read_bytes())
    if len(names) != info['commands'] or any(not re.fullmatch('[a-zA-Z][a-zA-Z0-9_]*', k) for k in names):
        raise ValueError('Invalid command inventory')
    for name, row in names.items():
        if row['link'] not in ('apps-raw.rsp','apps-link.rsp') or 'main.cpp' not in row['units']:
            raise ValueError('Invalid build recipe for ' + name)
        if any(not re.fullmatch(r'[\w-]+\.cpp', unit, re.ASCII) for unit in row['units']):
            raise ValueError('Invalid compilation unit name for ' + name)
    if digest(ROOT/'bin/isis.dll') != info['isis.dll']:
        raise ValueError('Use the corresponding version of the ISIS runtime')
    return names, info


def profile():
    """Hash shared headers and build inputs. Private sources are checked per command."""
    code = hashlib.sha256()
    paths = [SDK/k for k in ('build_apps.py','Build-Apps.cmd','sdk-info.json','compile.rsp','apps-link.rsp','apps-raw.rsp')]
    for folder in ('include','lib','ucrt64'):
        paths.extend(p for p in (SDK/folder).rglob('*') if p.is_file()
                     and p.name.casefold() not in ('thumbs.db','desktop.ini','.ds_store'))
    for file in sorted(paths, key=lambda p:p.relative_to(SDK).as_posix()):
        name = file.relative_to(SDK).as_posix()
        code.update((digest(file)+'  '+name+'\n').encode('utf8'))
    return code.hexdigest()


def app_profile(name,recipe,signature):
    body = json.dumps(recipe,sort_keys=True).encode('ascii')
    h = hashlib.sha256(signature.encode('ascii')+b'\n'+body+b'\n')
    for source in sorted((SDK/'apps'/name).iterdir(), key=lambda p:p.name):
        if source.is_file() and source.name.casefold() not in ('thumbs.db','desktop.ini','.ds_store'):
            h.update((digest(source)+'  '+source.name+'\n').encode('utf8'))
    return h.hexdigest()


def compiler_environment():
    env = os.environ.copy()
    for name in ('COMPILER_PATH','CPATH','LIBRARY_PATH','GCC_EXEC_PREFIX','CPLUS_INCLUDE_PATH',
                 'C_INCLUDE_PATH','INCLUDE','LIB','DEPENDENCIES_OUTPUT','GCC_COMPARE_DEBUG'):
        env.pop(name, None)
    env['PATH'] = str(CXX.parent)+';'+env['SYSTEMROOT']+'\\System32;'+env['SYSTEMROOT']
    return env


def previous(name, signature):
    exe = PROGRAMS/(name+'.exe')
    try:
        row = json.loads((RESULTS/(name+'.json')).read_bytes())
        if (row['name'] == name and row['profile'] == signature and row['status'] == 'PASS'
                and row['sha256'] == digest(exe)):
            return row
    except (OSError, ValueError, KeyError, TypeError):
        pass
    return None


def build_one(name, recipe, signature, env, resume):
    profile_id = signature
    signature = app_profile(name,recipe,profile_id)
    if resume:
        prev = previous(name,signature)
        if prev is not None:
            return prev, True
    start = time.monotonic()
    file = RESULTS/(name+'.json')
    log = LOGS/(name+'.log')
    row = dict(name=name, profile=signature, status='STARTED', steps=[])
    save(file,row)
    objdir = Path('out/obj')/name
    (SDK/objdir).mkdir(exist_ok=True, parents=True)
    with log.open('wb') as messages:
        def call(args):
            messages.write((subprocess.list2cmdline(['g++',*args])+'\r\n').encode('utf8'))
            messages.flush()
            run = subprocess.run([CXX,*args], env=env, cwd=SDK, stdin=subprocess.DEVNULL,
                                 stdout=messages, stderr=subprocess.STDOUT)
            row['steps'].append(dict(args=args,exit=run.returncode))
            if run.returncode:
                raise RuntimeError('GCC exit '+str(run.returncode))
        try:
            objects = []
            for unit in sorted(recipe['units']):
                source = 'apps/'+name+'/'+unit
                obj = (objdir/(Path(unit).stem+'.o')).as_posix()
                call(['@compile.rsp','-include','include/isis/precomp.h','-c',source,'-o',obj])
                objects.append(obj)
            target = 'out/apps/'+name+'.exe'
            temp = (objdir/(name+'.exe')).as_posix()
            call([*objects,'@'+recipe['link'],'-o',temp])
            binary = SDK/target
            os.replace(SDK/temp,binary)
            if app_profile(name,recipe,profile_id) != signature:
                raise RuntimeError('Application source changed during compilation')
            row.update(status='PASS',sha256=digest(binary),bytes=binary.stat().st_size)
        except (OSError, RuntimeError) as error:
            row.update(status='FAIL',reason=str(error))
    row.update(seconds=round(time.monotonic()-start,3),log=digest(log))
    save(file,row)
    return row, False


def configure(parser):
    parser.add_argument('names',nargs='*',help='One or more application names')
    parser.add_argument('--all',action='store_true',help='Select the entire command inventory')
    parser.add_argument('--jobs',type=int,choices=range(1,7),default=2,help='Parallel workers, default 2')


def selected(parser, args, recipes):
    if bool(args.names) == args.all:
        parser.error('Choose named commands or --all')
    names = sorted(recipes) if args.all else list(dict.fromkeys(args.names))
    for name in names:
        if name not in recipes:
            parser.error('Unknown application '+name)
    return names


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    configure(parser)
    parser.add_argument('--list',action='store_true')
    parser.add_argument('--resume',action='store_true',help='Reuse only verified outputs of this SDK')
    args = parser.parse_args()
    recipes, info = metadata()
    if args.list:
        print('\n'.join(sorted(recipes)))
        return 0
    names = selected(parser,args,recipes)
    for folder in (PROGRAMS,RESULTS,LOGS):
        folder.mkdir(exist_ok=True,parents=True)
    env = compiler_environment()
    version = subprocess.check_output([CXX,'--version'],env=env,cwd=SDK).decode('utf8','replace').splitlines()[0]
    print(version)
    print('Checking compiler, libraries, sources and headers...')
    signature = profile()
    print('SDK inputs', signature, flush=True)
    summary = dict(status='STARTED',library=info['isis.dll'],profile=signature,compiler=version,commands=names,
                   passed=[],failed=[],reused=[])
    save(OUT/'build.json',summary)
    with concurrent.futures.ThreadPoolExecutor(args.jobs) as workers:
        futures = [workers.submit(build_one,k,recipes[k],signature,env,args.resume) for k in names]
        for i,future in enumerate(concurrent.futures.as_completed(futures),1):
            row, reused = future.result()
            key = row['name']
            ok = row['status']=='PASS'
            summary['passed' if ok else 'failed'].append(key)
            if reused:
                summary['reused'].append(key)
            print(f'[{i}/{len(names)}]',key,row['status'],'cached' if reused else row['seconds'],
                  '' if ok else 'see out/logs/'+key+'.log',flush=True)
            save(OUT/'build.json',summary)
    summary['status'] = 'FAIL' if summary['failed'] else 'PASS'
    save(OUT/'build.json',summary)
    print('Built',len(summary['passed']),'of',len(names),'commands. See out/build.json.')
    return int(bool(summary['failed']))


if __name__ == '__main__':
    raise SystemExit(main())
