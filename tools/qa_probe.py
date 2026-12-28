"""Development-only runner to diagnose each upstream GoogleTest group independently."""
import argparse,concurrent.futures,threading,collections,time,traceback
import os,sys,tempfile,json,hashlib,re,shutil
from pathlib import Path
tests=Path(__file__).resolve().parent.parent/'tests'
sys.path.insert(0,str(tests))
from inventory import signature
from package_identity import filehash
from cpp_trials import discover,Workspace,prepare,run_group,WIN
def write(dest,obj):
    temp=dest.with_suffix('.writing')
    temp.write_text(json.dumps(obj,allow_nan=False,ensure_ascii=False,indent=1)+'\n',encoding='utf8')
    os.replace(temp,dest)
def main():
    p=argparse.ArgumentParser()
    p.add_argument('kit',type=Path)
    p.add_argument('exe',type=Path)
    p.add_argument('fixtures',type=Path)
    p.add_argument('results',type=Path)
    p.add_argument('--include',default='.*')
    p.add_argument('--tests',default='.*')
    p.add_argument('--priority',help='Run matching groups first without excluding any selected groups')
    p.add_argument('--timings',type=Path,help='Within each priority, run shorter groups first using a matching reference inventory')
    p.add_argument('--jobs',type=int,default=2)
    p.add_argument('--discover',action='store_true')
    p.add_argument('--disabled-only',action='store_true',help='Diagnostic only, use a separate results directory')
    p.add_argument('--retry',action='store_true')
    p.add_argument('--limit',type=int,default=1800)
    opt=p.parse_args()
    kit=opt.kit.resolve()
    exe=opt.exe.resolve(strict=True)
    archive=opt.fixtures.resolve(strict=True)
    results=opt.results.resolve()
    results.mkdir(exist_ok=True,parents=True)
    seed=kit/'etc/SpiceQL/spiceqldb.hdf'
    with tempfile.TemporaryDirectory(prefix='qt-',ignore_cleanup_errors=True) as area:
        parent=Path(area).resolve()
        if WIN:
            import run_suite
            run_suite.ROOT=kit
            run_suite.BIN=kit/'bin'
            env=run_suite.environment(parent,True)
            os.environ.update(env)
            add_dll=os.add_dll_directory(str(kit/'bin'))
        else:
            env=os.environ.copy()
            # Installed Linux binaries may omit TestPreferences. Mount the
            # matching source copy alongside links in an isolated workspace.
            baseline=Path(env['ISISROOT'])
            prefix=parent/'reference'
            prefix.mkdir()
            for part in ('appdata','bin','lib','etc','share','IsisPreferences','ale_version.txt','isis_version.txt'):
                if (baseline/part).exists():(prefix/part).symlink_to(baseline/part)
            shutil.copyfile(kit/'TestPreferences',prefix/'TestPreferences')
            env.update(ISISROOT=str(prefix),ISISDATA=(kit/'data').as_posix(),ISIS_SAMPLES=(kit/'samples').as_posix(),
                       SPICEROOT=(kit/'data').as_posix(),ALESPICEROOT=(kit/'data').as_posix())
        listing=discover(exe,prepare(parent,env,seed),parent)
        print('Listed',len(listing),'groups,',sum(map(len,listing.values())),'test instances',flush=True)
        write(results/'inventory.json',listing)
        from cpp_records import build_profile
        profile=build_profile(kit,exe,kit/'bin/isis.dll' if WIN else Path(env['ISISROOT'])/'lib/libisis.so',archive)
        if opt.disabled_only:profile['diagnostic']='upstream disabled only'
        if (results/'build.json').is_file() and bool(json.loads((results/'build.json').read_bytes()).get('diagnostic'))!=opt.disabled_only:
            raise ValueError('Do not mix disabled diagnostics with a regular test run')
        write(results/'build.json',profile)
        if opt.discover:return 0
        counts=collections.Counter()
        statuses=collections.Counter()
        lanes=threading.local()
        def worker(group,keys):
            out=results/(group+'.group.json')
            logfile=results/(group+'.log')
            key=signature([profile,group,keys])
            if out.exists():
                try:
                    prev=json.loads(out.read_bytes())
                    if prev.get('key')==key and (not opt.retry or prev['status']=='PASS'):return prev
                except ValueError:pass
            try:
                if not hasattr(lanes,'files'):lanes.files=Workspace(parent,archive)
                row=run_group(exe,lanes.files,env,seed,group,keys,logfile,opt.limit,disabled_diagnostic=opt.disabled_only)
            except Exception as exc:
                row=dict(group=group,ids=keys,status='FAIL',checks=0,reason=str(exc)[:420],detail=traceback.format_exc()[-1000:])
            row['key']=key
            write(out,row)
            return row
        todo=[(g,[key for key in ids if re.search(opt.tests,key) and (not opt.disabled_only or 'DISABLED_' in key)]) for g,ids in listing.items() if re.search(opt.include,g)]
        todo=[(g,ids) for g,ids in todo if ids]
        if not todo:raise ValueError('No groups selected')
        timings={}
        if opt.timings:
            prior=json.loads((opt.timings/'inventory.json').read_bytes())
            if prior!=listing:raise ValueError('Timing source has a different test inventory')
            for group,_ in todo:
                row=json.loads((opt.timings/(group+'.group.json')).read_bytes())
                timings[group]=float(row.get('seconds') or 0)
        if opt.priority or opt.timings:
            todo.sort(key=lambda pair:(bool(opt.priority and not re.search(opt.priority,pair[0])),timings.get(pair[0],0)))
        with concurrent.futures.ThreadPoolExecutor(max_workers=opt.jobs) as pool:
            pending=[pool.submit(worker,g,ids)for g,ids in todo]
            for i,job in enumerate(concurrent.futures.as_completed(pending),1):
                row=job.result()
                if 'cpp' in row:counts.update(row['cpp'].values())
                else:counts['INCOMPLETE']+=len(row['ids'])
                statuses.update([row['status']])
                print(i,len(todo),row['group'],row['status'],round(row.get('seconds',0)),dict(counts),row.get('reason','')[:115],flush=True)
        write(results/'totals.json',dict(groups=statuses,tests=counts))
        return int(any(s!='PASS' for s in statuses))
if __name__=='__main__':sys.exit(main())
