"""Run ISIS -help on the Linux host for every application with a parameter form.
These controls cover the public names, choices, defaults and their order.
"""
from layout import a,w,build,linux,out
import json,sys,hashlib,re,collections,concurrent.futures,tempfile,subprocess,argparse
sys.path.insert(0,str(a/'tests'))
from form_checks import targets
from package_identity import filehash
from inventory import signature
from replay import save
folder=build/'help-controls'

def source(plan,root):
    programs=targets(plan)
    if len(programs)!=358 or programs.get('isisui')!='stats':raise ValueError('Review command inventory')
    dll=filehash(linux/'lib/libisis.so')
    result={}
    for app,form in programs.items():
        config=plan['apps'][form]
        exe=linux/'bin'/app
        xml=linux/'bin/xml'/(form+'.xml')
        file=root/'bin/xml'/(form+'.xml')
        digest=filehash(file)
        if digest!=filehash(xml) or digest!=config['xml_sha256']:raise ValueError('Review '+form+' XML')
        result[app]=dict(program=filehash(exe),form=form,xml=digest)
    return dict(source=filehash(a/'tools/parameter_control.py'),
                linux=dll,programs=result)

def collect(jobs):
    from text_capture import environment
    env=environment()
    plan=json.loads((out/'tests/plan.json').read_bytes())
    profile=source(plan,out)
    folder.mkdir(exist_ok=True)
    save(folder/'profile.json',profile)
    def run(app):
        info=profile['programs'][app]
        stamp=signature([app,info,profile['source'],profile['linux']])
        record=folder/(app+'.json')
        body=folder/(app+'.txt')
        if record.is_file() and body.is_file():
            row=json.loads(record.read_bytes())
            if row.get('id')==stamp and row.get('output')==filehash(body) and row.get('exit')==0:return row
        with tempfile.TemporaryDirectory(prefix='help-',dir=w/'scratch',ignore_cleanup_errors=True)as wd:
            config=dict(env,HOME=wd,PWD=wd,TEMP=wd,TMPDIR=wd,TEMPORARY=wd,TMP=wd,SPICEQL_CACHE_DIR=wd)
            args=[linux/'bin'/app,*(['stats'] if app=='isisui' else []),'-help']
            job=subprocess.run(args,env=config,cwd=wd,stdin=subprocess.DEVNULL,stdout=subprocess.PIPE,
                               stderr=subprocess.STDOUT,timeout=100)
        body.write_bytes(job.stdout)
        row=dict(id=stamp,app=app,exit=job.returncode,output=filehash(body))
        save(record,row)
        return row
    counts=collections.Counter()
    with concurrent.futures.ThreadPoolExecutor(jobs)as pool:
        for n,item in enumerate(pool.map(run,profile['programs']),1):
            counts[item['exit']]+=1
            if n%40==0 or n==len(profile['programs']) or item['exit']:print(n,item['app'],dict(counts),flush=True)
    return int(set(counts)!={0})

if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('--jobs',type=int,default=2)
    sys.exit(collect(p.parse_args().jobs))
