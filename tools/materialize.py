"""Freeze all successful references, cases, roots and original hashes into the kit.
Preserve unavailable reference cases in a separate inventory. They are never counted as passes.
"""
from layout import *
from stage import update
from runtime import copy
import re,sys,hashlib,collections,xml.etree.ElementTree as ET
from pathlib import PureWindowsPath
tests=out/'tests'
val=out/'validation'
def digest(path):
    with path.open('rb') as stream:return hashlib.file_digest(stream,'sha256').hexdigest()
def clean(x):
    return str(x).replace(str(out/'data'),'@data@').replace(str(out),'@root@').replace(str(linux),'@linux@').replace(str(w),'@build@').replace(str(src),'@source@').replace(str(repo),'@work@')
def dump(p,v,pretty=False):
    text=json.dumps(v,ensure_ascii=False,allow_nan=False,indent=1 if pretty else None)
    if str(repo) in text or str(linux) in text:raise RuntimeError('Absolute build path in '+p.name)
    update(p,text+'\n')
def scripts():
    for f in (a/'tests').glob('*.py'):update(tests/f.name,f.read_bytes())
    if (build/'angle-reference.json').is_file():update(tests/'angle-reference.json',(build/'angle-reference.json').read_bytes())
    if (build/'rotation-reference.json').is_file():update(tests/'rotation-reference.json',(build/'rotation-reference.json').read_bytes())
    if (build/'segment-reference.json').is_file():update(tests/'segment-reference.json',(build/'segment-reference.json').read_bytes())
    for f in (a/'launchers').glob('*.cmd'):
        update(out/f.name,f.read_text().replace('\n','\r\n'))
    if (a/'QUICKSTART.md').is_file():update(out/'README.txt',b'\xef\xbb\xbf'+(a/'QUICKSTART.md').read_text().replace('\n','\r\n').encode())
def add_source(item,pmap):
    if item.startswith('@samples@/'):
        p=out/'samples'/item[10:]
        if not p.exists():raise FileNotFoundError(p)
        return item
    if item.startswith('@data@/'):return item
    f=Path(item)
    if not (f.is_absolute() and any(f.is_relative_to(folder) for folder in (w/'official',src,dep,w/'custom-inputs'))):raise ValueError(f)
    tag=digest(f)
    f2=out/'samples/fixtures'/tag[:2]/tag
    if not f2.is_file():copy(f,f2)
    if f.stat().st_size!=f2.stat().st_size:raise ValueError(tag)
    name=f.relative_to(w/'official').as_posix() if f.is_relative_to(w/'official') else 'source/'+f.name
    pmap[name]={'sha256':tag,'size':f.stat().st_size}
    return '@samples@/'+f2.relative_to(out/'samples').as_posix()
def emit():
    # The upstream host-side sample creation shell script is not test data.
    # Keep it outside the immutable data tree used for the Linux replay.
    utility=out/'samples/upstream/isisdata/make_isisdata_mockup.sh'
    if utility.exists():
        if utility.is_symlink() or digest(utility)!=digest(src/'tests/data/isisdata'/utility.name):
            raise ValueError('Unexpected local sample generation script')
        unused=build/'unshipped'
        unused.mkdir(exist_ok=True)
        for i in range(10000):
            preserved=unused/(str(i)+'-'+utility.name)
            if not preserved.exists():
                utility.rename(preserved)
                break
        else:raise FileExistsError(unused)
    inv=json.loads((build/'inventory.json').read_bytes())
    apps=inv['apps']
    for app,d in apps.items():
        f=out/'bin/xml'/(app+'.xml')
        d['help_names']=[p.attrib['name'].strip().upper() for p in ET.parse(f).findall('.//parameter')] if f.exists() else []
    routines=set()
    for f in sorted((out/'lib').glob('*.plugin')):
        routines.update(re.findall(r'^\s*Routine\s*=\s*([a-zA-Z_0-9]+)',f.read_text(),re.M|re.I))
    assert len(apps)==367 and len(routines)==107
    cases=[]
    excluded=[]
    pmap={}
    ids=set()
    coverage=collections.defaultdict(list)
    chains=build/'chains_cases.json'
    more={c['id']:c for c in json.loads(chains.read_bytes())} if chains.exists() else {}
    expanded=[]
    untested=[]
    for group in ('official','extended','imaging','processing','networks','missions','more','special','plus','cameras','edgecases','remaining','stability','dempairs','observations'):
        source=build/(group+'_cases.json')
        if not source.exists():continue
        for c in json.loads(source.read_bytes()):
            key=c['id']
            assert key.casefold() not in ids and re.fullmatch(r'[A-Za-z0-9_-]+',key),key
            ids.add(key.casefold())
            res=w/'results'/group/(key+'.json')
            r=json.loads(res.read_bytes()) if res.is_file() else {}
            if group=='official' and key in more:
                full=w/'results/chains'/(key+'.json')
                record=json.loads(full.read_bytes()) if full.exists() else {}
                if record.get('status')=='PASS' and record['case']==more[key]:
                    r=record
                    c=more[key]
                    expanded.append(key)
                else:
                    untested.append({'id':key,'status':record.get('status','PENDING'),
                        'reason':clean(record.get('detail',record.get('reason','')))[-440:]})
            if r.get('status')!='PASS' or c!=r.get('case'):
                reason=r.get('status','NO_REFERENCE') if c==r.get('case') or not r else 'PLAN_UPDATED'
                excluded.append({'id':key,'app':c['app'],'status':reason,'detail':clean(r.get('detail',r.get('reason','')))[-680:]})
                continue
            for k,v in c.get('inputs',{}).items():
                path=PureWindowsPath(k)
                assert not path.drive and '..' not in path.parts and not path.root and ':' not in k
                c['inputs'][k]=add_source(v,pmap)
            steps={s[0] for s in c['steps'] if not s[0].startswith('@')}
            assert steps<=set(apps),steps-set(apps)
            if c['kind']!='negative':
                for app in steps:coverage[app].append(key)
            if r.get('pixels'):
                c['pixels']=r['pixels']
                for item in c['pixels'].values():
                    digeststr=item['sha256']
                    assert re.fullmatch('[a-f0-9]{64}',digeststr)
                    name=Path(digeststr[:2],digeststr+'.gz')
                    copy(w/'golden'/name,val/'pixels'/name)
            c['reference']=r['reference']
            # Process durations are host-dependent. Preserve them in the Linux
            # provenance, separate from the results to be numerically compared.
            c['linux_seconds']=r.get('seconds')
            for signals in [c['reference']['stdout'],*c['reference']['files'].values()]:
                numbers=signals.get('numbers')
                if numbers:
                    for k in list(numbers):
                        if k.split('/')[0] in ('elapsed_time','totalelapsedtime','elapsedtime'):del numbers[k]
                    if not numbers:signals.pop('numbers')
            # Native USB runs can be slower than a warm local SSD. Use a
            # separate budget per command, independent of numerical criteria.
            longest=max([step.get('seconds',0) for step in r['steps']]+[0])
            # Heavy geometry over many pixels can be an order of magnitude
            # slower on Wine, cold USB media or hosts with antivirus scanning.
            c['windows_timeout']=max(900,int(20*longest+600),4*c.get('timeout',150))
            if c['app'] in ('pixel2map','smtk','hijitter','fplanemap','hicalproc','cnetref','ringscam2map','thmproc','cnethist'):
                c['windows_timeout']=max(3600,c['windows_timeout'])
            c['group']='chains' if key in expanded else group
            cases.append(c)
    geo={}
    for live,fn in ((False,'webref'),(True,'webreal')):
        info=json.loads((w/f'logs/{fn}.json').read_bytes())
        assert info['status']=='PASS'
        geo[info['id']]=info['ground']
    terrain=json.loads((build/'remote-terrain/webdemlinux1/result.json').read_bytes())
    assert terrain['id']=='WEB-Terrain' and terrain['status']=='PASS' and terrain['remote_geotiff']
    geo[terrain['id']]=terrain['ground']
    models=json.loads((build/'model-checks.json').read_bytes()) if (build/'model-checks.json').is_file() else []
    for profile in models:
        path=dep/'usgscsm/tests/data'/(profile['name']+'.json')
        profile['file']=add_source(str(path),pmap)
    dump(tests/'plan.json',dict(version=2,gui_trials=True,ipce_project=True,angle_check=True,apps=apps,routines=sorted(routines),cases=cases,ground=geo,models=models))
    dump(val/'linux-unavailable.json',excluded,True)
    dump(val/'fixture-sources.json',pmap)
    dump(val/'multi-command.json',dict(expanded=expanded,remaining=untested),True)
    dump(val/'case-index.json',{k:coverage.get(k,[]) for k in sorted(apps)},True)
    dump(val/'source-manifest.json',inv)
    print('Tests',len(cases),'References',len(coverage),'apps',len(excluded),'pending',len(pmap),'sources',flush=True)
    print('Prioritize',' '.join(sorted(set(apps)-set(coverage))),flush=True)
if __name__=='__main__':
    scripts()
    if '--scripts' not in sys.argv:emit()
