"""Run each original unitTest.cpp with its own directory and immutable inputs."""
from pathlib import Path
import os,sys,shutil,tempfile,json,traceback,collections,concurrent.futures,zipfile,re,argparse
tests=Path(__file__).resolve().parents[1]/'tests'
sys.path.insert(0,str(tests))
from inventory import signature
from package_identity import filehash
from class_trials import run,WIN,catalog
from class_compare import checksum
def write(dest,info):
    tmp=dest.with_suffix('.writing')
    tmp.write_text(json.dumps(info,allow_nan=False,indent=1)+'\n',encoding='utf8')
    os.replace(tmp,dest)
def profile(kit,dll,seed):
    return dict(compiler_platform='windows' if WIN else 'linux',lib=filehash(dll),
        preferences=filehash(kit/'TestPreferences'),seed=filehash(seed),
        scripts={n:filehash(tests/n) for n in ('driver.py','class_trials.py','class_compare.py','mosaic_review.py')},
        probe=filehash(Path(__file__)))
def main():
    opt=argparse.ArgumentParser(description=__doc__)
    opt.add_argument('kit',type=Path)
    opt.add_argument('files',type=Path)
    opt.add_argument('results',type=Path)
    opt.add_argument('--host',type=Path)
    opt.add_argument('--jobs',type=int,default=2)
    opt.add_argument('--include',default='.*')
    opt.add_argument('--retry',action='store_true')
    opt.add_argument('--keep',action='store_true')
    opt.add_argument('--limit',type=int,default=270)
    opt=opt.parse_args()
    kit=opt.kit.resolve()
    results=opt.results.resolve()
    tree=opt.files.resolve()
    val=tree/'ready/validation'
    test_cases=catalog(val)
    names=[k for k in sorted(test_cases) if re.search(opt.include,k)]
    if not names:raise ValueError('No test programs')
    if WIN and not opt.host:raise ValueError('Supply an independent Linux result set')
    results.mkdir(exist_ok=True,parents=True)
    seed=kit/'etc/SpiceQL/spiceqldb.hdf'
    with tempfile.TemporaryDirectory(prefix='cc-',ignore_cleanup_errors=True) as work:
        area=Path(work).resolve()
        if WIN:
            import run_suite
            run_suite.ROOT=kit
            run_suite.BIN=kit/'bin'
            env=run_suite.environment(area,True)
            os.environ.update(env)
            bin_dll=os.add_dll_directory(str(kit/'bin'))
            dll=kit/'bin/isis.dll'
        else:
            env=os.environ.copy()
            baseline=Path(env['ISISROOT'])
            root=area/'reference'
            root.mkdir()
            for name in ('appdata','bin','lib','etc','share','IsisPreferences','ale_version.txt','isis_version.txt'):
                if (baseline/name).exists():(root/name).symlink_to(baseline/name)
            shutil.copyfile(kit/'TestPreferences',root/'TestPreferences')
            env.update(ISISROOT=root.as_posix(),ISISDATA=(kit/'data').as_posix(),
                SPICEROOT=(kit/'data').as_posix(),ALESPICEROOT=(kit/'data').as_posix())
            dll=baseline/'lib/libisis.so'
        config=profile(kit,dll,seed)
        write(results/'build.json',config)
        def worker(key):
            entry=test_cases[key]
            exe=tree/('pe' if WIN else 'host')/key/('unitTest.exe' if WIN else 'unitTest')
            record=results/(key+'.class.json')
            try:
                binary=filehash(exe)
                host=json.loads((opt.host/(key+'.class.json')).read_bytes()) if opt.host else None
                code=signature([config,entry,binary,host and host['key']])
                if record.is_file():
                    old=json.loads(record.read_bytes())
                    if old.get('key')==code and (not opt.retry or old['status']=='PASS'):return old
                with tempfile.TemporaryDirectory(prefix='c-',dir=area,ignore_cleanup_errors=True) as temp:
                    folder=Path(temp)
                    log=results/(key+'.log')
                    row,text=run(key,entry,exe,kit,val,folder,env,log,opt.limit,host)
                    row.update(app=key,key=code,text=text,binary=binary,inputs=signature(entry),profile=signature(config))
                    if opt.keep:shutil.copytree(folder,results/'work'/key,dirs_exist_ok=True)
            except Exception as exc:
                row=dict(app=key,status='INCOMPLETE',reason=str(exc)[:290],detail=traceback.format_exc()[-1024:])
            write(record,row)
            return row
        counts=collections.Counter()
        with concurrent.futures.ThreadPoolExecutor(max_workers=opt.jobs) as pool:
            tasks=[pool.submit(worker,k) for k in names]
            for i,task in enumerate(concurrent.futures.as_completed(tasks),1):
                item=task.result()
                counts[item['status']]+=1
                print(i,len(tasks),item['app'],item['status'],item.get('seconds'),item.get('reason','')[:130],dict(counts),flush=True)
        write(results/'totals.json',counts)
        return int(any(c!='PASS' for c in counts))
if __name__=='__main__':sys.exit(main())
