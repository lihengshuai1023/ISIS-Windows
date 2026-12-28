"""Add the upstream C++ runner and a complete Linux status ledger to a staged kit."""
from layout import *
import collections,sys,shutil,zipfile,re
sys.path.insert(0,str(a/'tests'))
from package_identity import filehash
from inventory import signature
from cpp_records import inventory,verify,summary,build_profile

def get(path):return json.loads(path.read_bytes())
def add(root,plan,host,discovery):
    val=root/'validation'
    d=build/'gtest'
    windows=d/'full/isis-tests.exe'
    runner=d/'host/full/isis-tests'
    archive=d/'cpp-data.zip'
    profile=build_profile(root,runner,linux/'lib/libisis.so',archive)
    if get(host/'build.json')!=profile:raise ValueError('Outdated C++ reference, generate a new Linux reference first')
    if get(discovery/'build.json')!=build_profile(root,windows,root/'bin/isis.dll',archive):
        raise ValueError('Recheck C++ group discovery with the production runner')
    both=get(discovery/'inventory.json')
    if both!=get(host/'inventory.json'):raise ValueError('Upstream test lists on the two platforms do not match')
    states={}
    excluded=[]
    details={}
    for name,keys in both.items():
        row=get(host/(name+'.group.json'))
        if row.get('key')!=signature([profile,name,keys]):raise ValueError('Stale or partial group '+name)
        subset=set(keys)
        actual=row.get('cpp',{})
        if actual and set(actual)!=subset:raise ValueError('Partial result for '+name)
        for k in keys:
            v=actual.get(k,'INCOMPLETE')
            if 'DISABLED_' in k:
                if v not in ('INCOMPLETE','DISABLED'):raise ValueError('Expected an upstream disabled test')
                excluded.append(k)
            else:states[k]=v
        details[name]={k:row.get(k)for k in ('status','exit','seconds','checks')}
        if row.get('issues'):
            details[name]['issues']={key:re.sub(r'/(?:tmp|var/tmp)/qt-[^/\s]+','@scratch@',text.replace(str(w),'@build@').replace(str(linux),'@root@').replace(str(src),'@source@'))
                                      for key,text in row['issues'].items()}
    timing={g:entry['seconds'] or 0.0 for g,entry in details.items()}
    plan['cpp']=dict(groups=both,timing=timing,linux=states,disabled=sorted(excluded),reference=profile,
                     upstream_sources=sum(get(d/'sources.json').values()),sources=get(d/'sources.json'),
                     adapted=get(d/'modified.json'))
    groups=inventory(plan['cpp'])
    if len(excluded)!=4 or len(groups)<200:raise ValueError('Recheck upstream C++ test inventory')
    shutil.copy2(windows,val/'isis-tests.exe')
    for name in ('cpp-data.json','cpp-data.zip'):
        shutil.copy2(d/name,val/name)
    (val/'cpp-linux.json').write_text(json.dumps(dict(profile=profile,groups=details,tests=states,disabled=sorted(excluded)),indent=1)+'\n')
    print('C++',len(groups),'groups,',len(states),'enabled,',len(excluded),'disabled, Linux',dict(collections.Counter(states.values())),flush=True)
    return plan

def audit(root,plan):
    val=root/'validation'
    cpp=plan['cpp']
    groups=inventory(cpp)
    if (len(groups)!=275 or len(cpp['groups'])!=276 or len(cpp['linux'])!=1744
        or cpp['upstream_sources']!=244 or cpp['sources']!=dict(main=237,core=5,sensor=2) or len(cpp['disabled'])!=4):raise ValueError('Bad C++ inventory')
    ledger=get(val/'cpp-linux.json')
    if cpp['linux']!=ledger['tests'] or ledger['profile']!=cpp['reference']:raise ValueError('Missing C++ reference')
    if set(ledger['groups'])!=set(cpp['groups']) or ledger['disabled']!=cpp['disabled']:raise ValueError('Group inventory drift')
    if set(k for v in ledger['groups'].values() for k in v.get('issues',{}))-set(cpp['linux']):
        raise ValueError('Unexpected upstream diagnostic')
    if any(k in (val/'cpp-linux.json').read_text() for k in (str(Path.home())+'/',str(w)+'/')):
        raise ValueError('Unexpected local path in Linux reference')
    ext=get(val/'cpp-external.json')
    if len(ext)!=41:raise ValueError('Incomplete external fixtures')
    for k,v in ext.items():
        path=val/'unit-data'/k
        if path.stat().st_size!=v['bytes'] or filehash(path)!=v['sha256']:raise ValueError(k)
    missions=get(val/'cpp-missions.json')
    orbits=get(val/'cpp-orbits.json')
    from qa_assets import assets,clocks
    if (set(missions)!=assets.keys() | clocks.keys() or len(missions)!=9 or orbits['assets']!=get(a/'tools/qa-orbits.json')
        or len(orbits['catalogs'])!=14):
        raise ValueError('Incomplete auxiliary kernel inventory')
    for group in (missions,orbits['assets'],orbits['catalogs']):
        for k,v in group.items():
            path=root/'data'/k
            if path.stat().st_size!=v['bytes'] or filehash(path)!=v['sha256']:raise ValueError(k)
    if any(not(root/'data'/k).is_file() for v in orbits['catalogs'].values() for k in v['inputs']):
        raise ValueError('Missing orbit data referenced by a kernel database')
    scripts=get(val/'cpp-data.json')
    archive=val/'cpp-data.zip'
    if len(scripts['sources'])!=727 or filehash(archive)!=scripts['archive_sha256'] or scripts['archive_sha256']!=cpp['reference']['archive']:
        raise ValueError('Bad embedded C++ data archive')
    if not (val/'isis-tests.exe').is_file():raise ValueError('C++ runner missing')
    with zipfile.ZipFile(archive) as z:
        if sorted(z.namelist())!=sorted(scripts['sources']) or z.testzip():raise ValueError('Bad C++ data inventory')
    return dict(active=len(cpp['linux']),groups=len(groups),disabled=len(cpp['disabled']),sources=len(scripts['sources']),external=len(ext),
                mission_files=len(missions)+len(orbits['assets']),catalogs=len(orbits['catalogs']))
