"""Shared validation of identifiable upstream C++ test results. No SDK required."""
import collections,re

def inventory(suite):
    if not suite:return []
    cases=[]
    names=set()
    for group,entries in sorted(suite['groups'].items()):
        if not re.fullmatch(r'[A-Za-z0-9_]+',group):raise ValueError('Bad C++ group')
        active=[]
        for key in entries:
            if key in names or not re.fullmatch('[A-Za-z0-9_/]+[.][A-Za-z0-9_/]+',key):
                raise ValueError('Bad or repeated C++ test name')
            names.add(key)
            if 'DISABLED_' not in key:active.append(key)
        if active:
            seconds=suite.get('timing',{}).get(group,0.0)
            if not isinstance(seconds,(int,float)) or not 0<=seconds<=86400:raise ValueError('Bad upstream duration')
            limit=min(14400,max(1800,round(300+seconds*24)))
            cases.append(dict(id='CPP-'+group,app='isis-tests',kind='upstream-cpp',group=group,
                              ids=active,linux_seconds=seconds,timeout=limit))
    if sorted(k for k in names if 'DISABLED_' in k)!=suite['disabled']:
        raise ValueError('Mismatched disabled test inventory')
    if names-set(suite['disabled'])!=set(suite['linux']):raise ValueError('Linux test inventory differs')
    if set(suite['linux'].values())-{'PASS','FAIL','SKIP','INCOMPLETE'}:raise ValueError('Invalid Linux baseline')
    return cases

def verify(case,result):
    if case['group']!=result['group'] or case['ids']!=result['ids']:raise ValueError('Unexpected upstream test group')
    ids=set(case['ids'])
    reported=result['cpp']
    if set(reported)!=ids or len(ids)!=result['checks']:raise ValueError('Incomplete upstream test record')
    counts=collections.Counter(reported.values())
    if set(counts)-{'PASS','FAIL','SKIP'}:raise ValueError('Bad upstream status')
    if result['exit']!=int(bool(counts['FAIL'])):raise ValueError('Upstream process status mismatch')
    if not set(result['issues']).issubset(ids):raise ValueError('Unknown upstream issue')
    if any(k not in result['issues'] for k,v in reported.items() if v=='FAIL'):raise ValueError('Missing assertion failure')
    if 'assertions' in result:
        failures=result['assertions']
        if set(failures)!={k for k,state in reported.items() if state=='FAIL'}:
            raise ValueError('Assertion inventory differs from failed tests')
        for name,entries in failures.items():
            if (not isinstance(entries,list) or not entries or
                not all(isinstance(v,str) and v for v in entries) or
                entries[0][:900]!=result['issues'][name]):
                raise ValueError('Missing or inconsistent assertion text')
    if result['status']!=('PASS' if counts['PASS']==len(ids) else 'REVIEW'):
        raise ValueError('Unexpected C++ group verdict')

def summary(plan,records):
    suite=plan.get('cpp')
    if not suite:return {}
    reference=suite['linux']
    observed={}
    for r in records:
        if r.get('kind')!='upstream-cpp':continue
        for k,v in r.get('cpp',{}).items():
            if k not in reference or k in observed:raise ValueError('Unexpected C++ result')
            observed[k]=v
    pending=sorted(reference.keys()-observed.keys())
    different={k:[reference[k],v]for k,v in sorted(observed.items())if v!=reference[k]}
    return dict(active=len(reference),reported=len(observed),pending=pending,
                counts=dict(collections.Counter(observed.values())),disabled=suite['disabled'],
                linux=dict(collections.Counter(reference.values())),differences=different)

def build_profile(kit,exe,lib,fixture):
    """Do not reuse development probes after changing a kernel, runner, library or test harness."""
    from pathlib import Path
    from package_identity import filehash
    common=Path(__file__).resolve().parent
    profile=dict(runner=filehash(exe),library=filehash(lib),archive=filehash(fixture),api=filehash(common/'cpp_trials.py'))
    profile['tools']={key:filehash(common/key) for key in ('cpp_records.py','driver.py')}
    profile['assets']={key:filehash(kit/key) for key in (
        'etc/SpiceQL/spiceqldb.hdf','TestPreferences','validation/cpp-external.json',
        'validation/cpp-missions.json','validation/cpp-orbits.json') if (kit/key).is_file()}
    return profile
