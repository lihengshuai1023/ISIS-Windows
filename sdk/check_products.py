"""Check selected native GCC commands against the kit's original Linux product references."""
from pathlib import Path
import argparse
import json
import os
import sys
import tempfile

SDK = Path(__file__).resolve().parent
sys.path.insert(0,str(SDK))
import build_apps as gcc
ROOT = gcc.ROOT
sys.path.insert(0,str(ROOT/'tests'))
from run_suite import environment, platform_name
from inventory import readplan, pixel_summary
from gcc_driver import process
import ctx_check


def measure(case, plan, folder, log):
    env = environment(folder,True)
    row = process(case,folder,env,case['reference'],save=log)
    if case['id']==ctx_check.KEY and row['status'] in ('PASS','REVIEW'):
        ctx_check.evaluate(ROOT,folder,log,env,plan,row)
    row.pop('observed',None)
    return row


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('--list',action='store_true')
    p.add_argument('cases',nargs='*',help='Optional case IDs from --list')
    args = p.parse_args()
    plan, tag = readplan(ROOT)
    wanted = json.loads((SDK/'data-trials.json').read_bytes())
    cases = {c['id']:c for c in plan['cases'] if c['id'] in wanted}
    if set(wanted)!=set(cases) or len(cases)!=36:
        raise ValueError('Test cases do not match the installed kit')

    def calls(key):
        return [s[0] for s in cases[key]['steps'] if not s[0].startswith('@')]

    if args.list:
        for key in wanted:
            print(key,' '.join(calls(key)))
        return 0
    keys = list(dict.fromkeys(args.cases)) or wanted
    if not set(keys).issubset(cases):
        p.error('Use case IDs from --list')
    programs = sorted({name for key in keys for name in calls(key)})
    recipes, info = gcc.metadata()
    print('Checking compiler, libraries, sources and headers...',flush=True)
    stamp = gcc.profile()
    report = dict(status='STARTED',library=info['isis.dll'],platform=platform_name(),profile=stamp,
                  driver=gcc.digest(SDK/'gcc_driver.py'),script=gcc.digest(Path(__file__)),plan=tag,
                  cases=keys,programs={},results={})
    for name in programs:
        receipt = gcc.previous(name,gcc.app_profile(name,recipes[name],stamp))
        if receipt is None:
            raise SystemExit('Run Build-Apps.cmd for '+name+' first')
        report['programs'][name] = receipt['sha256']
    dest = gcc.OUT/'products.json'
    gcc.save(dest,report)
    with os.add_dll_directory(str(ROOT/'bin')), tempfile.TemporaryDirectory(prefix='isis-product-') as directory:
        # Register GDAL and ISIS search paths before importing the raster readers.
        os.environ.update(environment(Path(directory),True))
        for n,key in enumerate(keys,1):
            case = cases[key]
            log = gcc.LOGS/(key+'.product.log')
            try:
                with tempfile.TemporaryDirectory(dir=directory,ignore_cleanup_errors=True) as d:
                    row = measure(case,plan,Path(d),log)
                    row['log'] = gcc.digest(log)
            except Exception as error:
                row = dict(id=key,status='FAIL',reason=str(error))
            report['results'][key] = row
            print(f'[{n}/{len(keys)}]',key,row['status'],row.get('reason',''),flush=True)
            gcc.save(dest,report)
    rows = list(report['results'].values())
    report['pixels'] = pixel_summary(rows)
    report['passed'] = sum(r['status']=='PASS' for r in rows)
    report['status'] = 'PASS' if report['passed']==len(keys) else 'REVIEW'
    if any(r['status']=='FAIL' for r in rows):
        report['status'] = 'FAIL'
    gcc.save(dest,report)
    print(report['status'],report['pixels'],'See out/products.json.')
    return int(report['status']!='PASS')


if __name__=='__main__':
    raise SystemExit(main())
