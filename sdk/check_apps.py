"""Run ISIS entry-point checks on the verified Windows GCC outputs, without replacing any installed EXE."""
from pathlib import Path
import argparse
import concurrent.futures
import json
import os
import sys
import tempfile

SDK = Path(__file__).resolve().parent
sys.path.insert(0, str(SDK))
import build_apps as gcc

ROOT = gcc.ROOT
sys.path.insert(0, str(ROOT/'tests'))
import run_suite
from inventory import inventory, readplan
from form_checks import save as save_forms
from help_parameters import save as save_parameters


def check(name, signature, recipe, case, plan):
    profile = gcc.app_profile(name,recipe,signature)
    receipt = gcc.previous(name,profile)
    log = gcc.LOGS/(name+'.test.log')
    if receipt is None:
        return dict(id=case['id'],app=name,kind=case['kind'],status='FAIL',reason='Missing or outdated GCC build')
    with tempfile.TemporaryDirectory(prefix='isis-cc-',ignore_cleanup_errors=True) as directory:
        folder = Path(directory)
        env = run_suite.environment(folder,True)
        # The directly invoked executable is always an SDK output. Plugins,
        # libraries, subcommands and XML stay in the original ISIS runtime.
        env['CSPICE_SHARED_LIB'] = (ROOT/'bin/libcspice.dll').as_posix()
        env['PATH'] = str(ROOT/'bin')+';'+os.environ['PATH']
        row = run_suite.localtest(case,folder,env,plan,log)
    row['sha256'] = gcc.digest(gcc.PROGRAMS/(name+'.exe'))
    if receipt['sha256'] != row['sha256']:
        raise ValueError('Executable changed during test')
    row['build'] = gcc.digest(gcc.RESULTS/(name+'.json'))
    row['log'] = gcc.digest(log)
    return row


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    gcc.configure(parser)
    args = parser.parse_args()
    recipes, info = gcc.metadata()
    names = gcc.selected(parser,args,recipes)
    plan, tag = readplan(ROOT)
    if set(recipes) != set(plan['apps']):
        raise ValueError('Runtime applications and SDK differ')
    inventory_rows = {c['app']:c for c in inventory(plan) if c['id'].startswith('CLI-')}
    if set(inventory_rows) != set(recipes):
        raise ValueError('The native interface checks are incomplete')
    if not gcc.PROGRAMS.is_dir():
        raise RuntimeError('Run Build-Apps.cmd first')
    print('Checking compiler, libraries, sources and headers...',flush=True)
    signature = gcc.profile()
    run_suite.BIN = gcc.PROGRAMS
    summary = dict(status='STARTED',platform=run_suite.platform_name(),profile=signature,
                   library=info['isis.dll'],script=gcc.digest(Path(__file__)),plan=tag,
                   commands=names,results={})
    result = gcc.OUT/'checks.json'
    gcc.save(result,summary)
    with os.add_dll_directory(str(ROOT/'bin')), concurrent.futures.ThreadPoolExecutor(args.jobs) as pool:
        tasks = {pool.submit(check,n,signature,recipes[n],inventory_rows[n],plan):n for n in names}
        for i,future in enumerate(concurrent.futures.as_completed(tasks),1):
            name = tasks[future]
            try:
                row = future.result()
            except Exception as error:
                row = run_suite.summaryitem(inventory_rows[name])
                row.update(status='FAIL',reason=str(error))
            summary['results'][name] = row
            print(f'[{i}/{len(names)}]',name,row['status'],row.get('reason',''),flush=True)
            if i%10 == 0 or row['status']!='PASS':
                gcc.save(result,summary)
    records = list(summary['results'].values())
    summary['passed'] = sum(r['status']=='PASS' for r in records)
    summary['status'] = 'PASS' if summary['passed']==len(names) else 'FAIL'
    if plan.get('forms'):
        summary['forms'] = save_forms(gcc.OUT,plan,records)
    if plan.get('help_parameters'):
        summary['parameters'] = save_parameters(gcc.OUT,plan,records)
    gcc.save(result,summary)
    print('Passed',summary['passed'],'of',len(names),'commands. See out/checks.json.')
    return int(summary['status']!='PASS')


if __name__=='__main__':
    raise SystemExit(main())
