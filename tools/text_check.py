"""Materialize original auxiliary products and compare the independently
captured Linux outputs. Include the exact textdiff script and its digest.
"""
from layout import a,build,src,linux,w
import argparse,collections,concurrent.futures,os,shutil,sys,tempfile,traceback,zipfile
from pathlib import Path
sys.path.insert(0,str(a/'tests'))
from text_capture import config,inputs,verified,environment,read,readplan,signature,save
from package_identity import filehash
from file_outputs import digest,payload
from public_text import validate_one,mode
from text_routes import base,original

folder=build/'ancillary72'
capture=build/'transcripts72'
archive='public-text.zip'
script='upstream_textdiff.py'

def auxiliary(plan):
    meta,cases,routes=config(plan)
    inv=read(base/'inventory.json')['files']
    controls={}
    for name in ('text_execution','file_outputs','file_network','public_text'):
        controls[name+'.py']=filehash(a/'tests'/(name+'.py'))
    inputs0=read(build/'replay/reference-profile.json')['programs']
    tools=('catlab','cathist','catoriglab','tabledump','campt','cnetmerge','lo2isis','cubediff','cnetdiff')
    if any(filehash(linux/'bin'/k)!=inputs0[k]for k in tools):raise ValueError('Different Linux tool')
    for group in routes.values():
        for rec in group.values():
            if mode(rec)=='SHA-256':continue
            path=original(rec,inv)
            data=path.read_bytes()
            if len(data)!=rec['bytes']or digest(data)!=rec['sha256']:raise ValueError('Invalid original text')
            if mode(rec)=='textdiff':rec['normalized']=digest(data.replace(b'\r\n',b'\n'))
    profile=dict(input=meta,source=filehash(Path(__file__)),reader=controls,route_tool=filehash(a/'tools/text_routes.py'),
                 legacy=filehash(src/'scripts/textdiff.py'),inventory=filehash(base/'inventory.json'),spec=signature(routes))
    return profile,cases,routes

def write_archive(dest,routes):
    inv=read(base/'inventory.json')['files']
    known={}
    for group in routes.values():
        for r in group.values():
            if mode(r)!='SHA-256':known[r['sha256']]=original(r,inv)
    temp=dest.with_suffix('.preparing')
    with zipfile.ZipFile(temp,'w',compression=zipfile.ZIP_DEFLATED,compresslevel=6)as bundle:
        for sha,path in sorted(known.items()):
            body=path.read_bytes()
            if digest(body)!=sha:raise ValueError('File identity changed')
            rec=zipfile.ZipInfo(sha,(2000,1,1,0,0,0))
            bundle.writestr(rec,body,compress_type=zipfile.ZIP_DEFLATED,compresslevel=6)
    os.replace(temp,dest)

def audit_archive(path,routes):
    names={r['sha256']for group in routes.values()for r in group.values() if mode(r)!='SHA-256'}
    with zipfile.ZipFile(path)as bundle:
        if set(bundle.namelist())!=names or len(bundle.namelist())!=len(names):raise ValueError('Archive roster changed')
        for sha in names:payload(bundle,sha)
    return filehash(path)

def token(profile,case,group,data):return signature([profile,case,group,data['token'],data['files'],data['log']])

def process(kit,jobs,partial):
    from text_execution import collect
    plan,_=readplan(kit)
    profile,cases,routes=auxiliary(plan)
    for part in ('validation','tests','results'):(folder/part).mkdir(exist_ok=True,parents=True)
    pkg=folder/'validation'/archive
    write_archive(pkg,routes)
    profile['archive']=audit_archive(pkg,routes)
    save(folder/'profile.json',profile)
    shutil.copyfile(src/'scripts/textdiff.py',folder/'tests'/script)
    config0=environment()
    def one(key):
        case=cases[key]
        paths=inputs(case,routes[key])
        area=capture/key
        data=verified(area,profile['input'],case,paths)
        dest=folder/'results'/(key+'.json')
        stamp=token(profile,case,routes[key],data)
        if dest.exists():
            row=read(dest)
            if row.get('token')==stamp and row.get('status')=='COMPLETE':return row
        record=dict(id=key,status='INCOMPLETE',token=stamp,public_text={})
        log=dest.with_suffix('.log')
        try:
            with tempfile.TemporaryDirectory(dir=w/'scratch',prefix='txt-',ignore_cleanup_errors=True)as td:
                root=Path(td)
                for name in paths:
                    (root/name).parent.mkdir(exist_ok=True,parents=True)
                    os.link(area/name,root/name)
                shutil.copyfile(area/'capture.log',log)
                cfg=dict(config0,HOME=td,PWD=td,TEMP=td,TMPDIR=td,SPICEQL_CACHE_DIR=td)
                with zipfile.ZipFile(pkg)as bundle:
                    row=collect(folder,case,routes[key],root,cfg,log,bundle)
                record['public_text']=row
                for name,rec in row.items():validate_one(routes[key][name],rec)
                record['status']='COMPLETE'
        except Exception as exc:
            with log.open('a')as f:f.write(traceback.format_exc())
            record['reason']=repr(exc)
        save(dest,record)
        return record
    queue=sorted(k for k in routes if not partial or (capture/k/'record.json').is_file())
    if not queue:raise ValueError('No available captures')
    print('Probing',len(queue),'of',len(routes),'workflows',flush=True)
    counts=collections.Counter()
    by_output=collections.Counter()
    with concurrent.futures.ThreadPoolExecutor(max_workers=jobs)as group:
        work=[group.submit(one,key)for key in queue]
        for i,f in enumerate(concurrent.futures.as_completed(work),1):
            row=f.result()
            counts[row['status']]+=1
            by_output.update(v['status']for v in row['public_text'].values())
            if i<=3 or i%20==0 or i==len(queue)or row['status']!='COMPLETE':
                print(i,len(queue),row['id'],dict(counts),row.get('reason',''),dict(by_output),flush=True)
    return int(counts['COMPLETE']!=len(queue))

def attach(plan,root):
    profile,cases,routes=auxiliary(plan)
    profile['archive']=audit_archive(folder/'validation'/archive,routes)
    if read(folder/'profile.json')!=profile:raise ValueError('Text checks differ from the current scripts')
    for key,group in routes.items():
        case=cases[key]
        data=verified(capture/key,profile['input'],case,inputs(case,group))
        row=read(folder/'results'/(key+'.json'))
        if (row['status']!='COMPLETE' or row['id']!=key or row['token']!=token(profile,case,group,data)
            or group.keys()!=row['public_text'].keys()):raise ValueError('Missing text controls '+key)
        for name,ref in group.items():
            left=row['public_text'][name]
            validate_one(ref,left)
            ref['linux']=left
    profile.update(products=signature(routes),scope='Auxiliary comparisons with the generic public archive and source snapshot. '
        'The unmodified ISIS textdiff checks numeric tokens and structure, not arbitrary string identity. '
        'Whole file and newline-normalized digests are retained separately. Recipes can differ from make.')
    shutil.copyfile(folder/'tests'/script,root/'tests'/script)
    shutil.copyfile(folder/'validation'/archive,root/'validation'/archive)
    plan['text_products']=routes
    plan['text_profile']=profile
    return audit(plan,root)

def audit(plan,root):
    profile=plan['text_profile']
    routes=plan['text_products']
    if (signature(routes)!=profile['products'] or filehash(root/'tests'/script)!=profile['legacy']
        or profile['archive']!=audit_archive(root/'validation'/archive,routes)
        or any(filehash(root/'tests'/name)!=code for name,code in profile['reader'].items())):
        raise ValueError('Different comparison engine or data')
    counts=collections.Counter();values=collections.Counter()
    sources=set()
    for group in routes.values():
        for spec in group.values():
            validate_one(spec,spec['linux'])
            sources.add((spec.get('collection','public'),spec['source']))
            counts[mode(spec)]+=1
            values[spec['linux']['status']]+=1
    snapshot=sum(group=='snapshot'for group,key in sources)
    if len(sources)!=sum(counts.values())or len(sources)!=463 or counts['textdiff']!=455 or snapshot!=5:
        raise ValueError('Incomplete supplemental file roster')
    return dict(workflows=len(routes),products=len(sources),source_files=snapshot,methods=dict(counts),linux=dict(values))

if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('kit',type=Path)
    p.add_argument('--partial',action='store_true')
    p.add_argument('--jobs',type=int,default=3)
    args=p.parse_args()
    sys.exit(process(args.kit.resolve(),args.jobs,args.partial))
