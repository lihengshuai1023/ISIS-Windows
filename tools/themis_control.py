"""Repeat THEMIS basemap workflows with independent two-pass radius statistics.

The regular reference is intentionally kept. Unlike direct camstats checks,
thmbasemap1 spawns its own child through $ISISROOT/bin. Test the effect of
changing only that child, comparing each image to the normal Linux result.
"""
from layout import a,src,linux,out,w,build
from pathlib import Path
import argparse,concurrent.futures,copy,json,math,os,shutil,sys,tempfile
sys.path.insert(0,str(a/'tests'))
from text_capture import environment
from package_identity import filehash
from inventory import readplan,signature
from comparison import compare
from driver import process
from replay import save

keys=('T-thmbasemap1-dayonly','T-thmbasemap1-nightonly')
fields=['localradiusstandarddeviation'+('/'+str(i) if i else '') for i in range(3)]
folder=build/'themis-control'
replacement=build/'reference-tools/camstats'
tools=('thmbasemap1','thm2isis','spiceinit','camstats','thmdriftcor','stretch','cosi','cubenorm','lineeq','stats','isis2gml')

def selection(plan):
    cases={c['id']:c for c in plan['cases'] if c['id']in keys}
    if set(cases)!=set(keys) or any(c['app']!='thmbasemap1' or len(c['steps'])!=1 for c in cases.values()):
        raise ValueError('Changed THEMIS cases')
    return cases

def values(observation):
    numbers=observation['stdout']['numbers']
    row=[numbers[t]for t in fields]
    if sum(t.startswith(fields[0])for t in numbers)!=3 or any(not math.isfinite(x) or x<=0 for x in row):
        raise ValueError('Expected three radius deviations')
    return row

def profile(cases):
    current=json.loads((build/'replay/reference-profile.json').read_bytes())
    hashes={name:filehash(linux/'bin'/name) for name in tools}
    for name,sha in hashes.items():
        if name in current['programs'] and current['programs'][name]!=sha:
            raise ValueError('Changed stock '+name)
    return dict(cases=signature(cases),stock=hashes,replay=signature(current),camstats=filehash(replacement),
                source=filehash(Path(__file__)),accumulator=filehash(a/'src/RadiusStatistics.inc'))

def one(case,area,kit,variant):
    env=environment()
    log=folder/(case['id']+'-'+variant+'.log')
    with tempfile.TemporaryDirectory(prefix='radius-',dir=area,ignore_cleanup_errors=True)as td:
        home=Path(td)
        if variant=='two_pass':
            launch=home/'bundle'
            (launch/'bin').mkdir(parents=True)
            for name in ('IsisPreferences','TestPreferences','appdata','etc','lib','share',
                         'isis_version.txt','ale_version.txt','bin/xml'):
                path=linux/name
                if path.exists():(launch/name).symlink_to(path)
            for name in tools:
                program=replacement if name=='camstats' else linux/'bin'/name
                (launch/'bin'/name).symlink_to(program)
            env.update(ISISROOT=str(launch))
        work=home/'work'
        work.mkdir()
        result=process(case,work,env,case['reference'],save=log,linux_replay=kit/'validation/pixels')
    if result['status'] not in ('PASS','REVIEW'):raise ValueError((case['id'],result.get('reason',''),log))
    data=result['observed']
    primary=case['reference']
    radius=values(data)
    same=copy.deepcopy(primary)
    same['stdout']['numbers'].update(zip(fields,radius))
    other=compare(same,data)[1]
    if other or (variant=='stock' and values(primary)!=radius):
        raise ValueError((case['id'],'Unrelated changes',other[:1]))
    images=result['pixels']
    if len(images)!=1 or any(row['status']!='EXACT'for row in images.values()):
        raise ValueError('Changed image in '+case['id'])
    return dict(values=radius,images={k:v['sha256'] for k,v in images.items()},status=result['status'],
                samples=sum(v['samples']for v in images.values()),checks=result['checks'],log_sha256=filehash(log))

def run(kit,jobs):
    plan,_=readplan(kit)
    cases=selection(plan)
    folder.mkdir(exist_ok=True,parents=True)
    record=dict(profile=profile(cases),workflows={k:{} for k in cases})
    with concurrent.futures.ThreadPoolExecutor(max_workers=jobs)as workers:
        tasks={workers.submit(one,c,w/'scratch',kit,v):(key,v)
               for v in ('two_pass','stock')for key,c in cases.items()}
        for task in concurrent.futures.as_completed(tasks):
            key,v=tasks[task]
            row=task.result()
            print(key,v,row['status'],row['values'],row['samples'],flush=True)
            record['workflows'][key][v]=row
    save(folder/'report.json',record)
    print('Verified',attach(plan)['samples'],flush=True)

def attach(plan):
    cases=selection(plan)
    record=json.loads((folder/'report.json').read_bytes())
    if record['profile']!=profile(cases)or sorted(record['workflows'])!=sorted(keys):
        raise ValueError('Unverified THEMIS run')
    for key,c in cases.items():
        group=record['workflows'][key]
        if set(group)!={'stock','two_pass'} or group['stock']['values']!=values(c['reference']):
            raise ValueError('Stale radius reference')
        for variant,entry in group.items():
            if (len(entry['values'])!=3 or not all(math.isfinite(x)and x>0 for x in entry['values'])
                or entry['images']!={k:v['sha256']for k,v in c['pixels'].items()}
                or entry['samples']!=sum(v['samples']for v in c['pixels'].values())
                or entry['log_sha256']!=filehash(folder/(key+'-'+variant+'.log'))):
                raise ValueError('Incomplete THEMIS control')
    record.update(fields=fields,samples=sum(r['stock']['samples'] for r in record['workflows'].values()),
                  scope='Same stock Linux thmbasemap1 executable and inputs. A second run replaces only its '
                  'camstats child with a two-pass variance calculation. Supplemental only.')
    plan['themis_radii']=record
    return record

if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('kit',type=Path)
    p.add_argument('--jobs',type=int,default=2)
    args=p.parse_args()
    run(args.kit.resolve(),args.jobs)
