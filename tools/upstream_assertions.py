"""Replay the raw real-machine GoogleTest diagnostics alongside local controls.

Older kits recorded the first failure of each test in JSON and every failure
in the console log. Preserve that distinction when processing returned runs.
This read-only analysis never modifies the archived run or GoogleTest binary.
"""
import argparse,collections,json,re,sys
from pathlib import Path
from layout import a
sys.path.insert(0,str(a/'tests'))
from package_identity import filehash
from inventory import inventory,readplan
from science_review import TESTS,check_original,require


def load(path):
    return json.loads(path.read_bytes())


def assertions(path,group):
    lines=path.read_text(encoding='utf-8-sig').splitlines()
    active=None
    messages=collections.defaultdict(list)
    for i,line in enumerate(lines):
        start=re.fullmatch(r'\[ RUN +\] (\S+)',line)
        if start:
            active=start[1]
        elif line.startswith('[  FAILED  ]') or line.startswith('[       OK ]'):
            active=None
        elif line.endswith(': Failure'):
            head=line.removesuffix(': Failure')
            require(active and head.startswith('build\\gtest\\src\\'+group+'.cpp:'),
                    'Unexpected source or orphan assertion')
            end=lines.index('',i+1)
            text='\n'.join([head,*lines[i+1:end]])+'\n'
            messages[active].append(text)
    return dict(messages)


def replay(kit,old,real,stock,raw,linux,windows):
    plan,sha=readplan(kit)
    meta=load(kit/'release.json')
    baseline=load(old/'release.json')
    initial=load(real/'run.json')
    require(initial['finished'] and initial['full'] and initial['release']==baseline['id']==meta['base_release']
            and initial['plan_sha256']==baseline['plan_sha256'] and meta['plan_sha256']==sha,
            'Different full deployment or release')
    jobs={v['id']:v for v in inventory(plan)}
    rows=[json.loads(s) for s in (real/'results.jsonl').read_bytes().splitlines()]
    previous={r['id']:r for r in rows}
    require(len(previous)==len(rows)==len(jobs) and set(jobs)==set(previous),'Missing observations')
    checks=plan['diagnosis']['science_checks']
    for d in (raw,stock,linux,windows):
        profile=load(d/'build.json')
        require(profile['archive']==checks['inputs'],'Different test fixture')
        if d in (raw,windows):
            runner=checks['original'] if d==raw else checks['exe']
            require(profile['runner']==runner and profile['library']==checks['library'],
                    'Wrong Windows test executable or library')
    result=[]
    for key,expected in TESTS.items():
        group=key[4:]
        original=previous[key]
        log=real/'logs'/(key+'.log')
        earlier=assertions(log,group)
        if 'assertions' in original:
            require(original['assertions']==earlier,'Log disagrees with the recorded assertions')
        prior=dict(original,assertions=earlier)
        latest,reference,new_linux,new_windows=(load(d/(group+'.group.json')) for d in
                                               (raw,stock,linux,windows))
        latest.update(id=key,app=jobs[key]['app'],kind=jobs[key]['kind'])
        require(latest['assertions']==assertions(raw/(group+'.log'),group),'Unverified local exercise')
        for row in (prior,latest):
            check_original(plan,jobs[key],row)
            require(all(row['issues'][name]==row['assertions'][name][0][:900] for name in expected),
                    'Incorrect first failure')
        require(prior['cpp']==latest['cpp'] and reference['cpp']=={
                    name:plan['cpp']['linux'][name] for name in prior['cpp']},'Changed raw test outcomes')
        controls={name+'Control':'PASS' for name in expected}
        for obs in (new_linux,new_windows):
            require(obs['status']=='PASS' and obs['exit']==0 and obs['cpp']==controls and
                    obs['checks']==len(controls) and not obs['issues'],'Independent control failed')
        for name in expected:
            numbers=[int(msg.partition('\n')[0].rsplit(':',1)[1]) for msg in earlier[name]]
            result.append(dict(group=key,name=name,lines=numbers,real=prior['cpp'][name],
                               linux_original=reference['cpp'][name],wine_original=latest['cpp'][name],
                               linux_control=new_linux['cpp'][name+'Control'],
                               wine_control=new_windows['cpp'][name+'Control'],
                               real_log=filehash(log),local_log=filehash(raw/(group+'.log')),
                               real_assertions=earlier[name],wine_assertions=latest['assertions'][name]))
    require(len(result)==5 and sum(len(r['lines']) for r in result)==13,'Different test inventory')
    return dict(real_batch=real.name,local_release=meta['id'],tests=result)


if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__)
    for name in ('kit','old','real','stock','raw','linux','windows'):
        parser.add_argument(name,type=Path)
    print(json.dumps(replay(**vars(parser.parse_args())),indent=1,allow_nan=False))
