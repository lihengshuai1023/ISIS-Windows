"""Independently rerun Linux commands producing the generic public cubes.
Record real ISIS cubediff outcomes using the original published files and
effective thresholds. Keep differences separate from the portability verdict.
"""
from layout import *
import argparse,concurrent.futures,collections,tempfile,sys,traceback
sys.path.insert(0,str(a/'tests'))
from package_identity import filehash
from inventory import readplan,signature
from replay import save
from public_images import validate,evaluate,summary
from public_streams import read

def config(root):
    plan,_=readplan(root)
    product=plan['published']
    cases={c['id']: {k:v for k,v in c.items()if k!='dem_pair'}
           for c in plan['cases']if c['id']in product}
    if (cases.keys()!=product.keys() or len(cases)!=410 or sum(map(len,product.values()))!=620
        or any(c.get('dem_oracle') or c.get('reference_fix') or c.get('stable_warp') or
               c.get('reference_plugin') or c.get('nac_scan') for c in cases.values())):
        raise ValueError('Review Linux public product scope')
    inputs=read(build/'replay/reference-profile.json')
    if filehash(root/'validation/published-cubes.zip')!=plan['public_cubes']['archive_sha256']:
        raise ValueError('Template archive changed')
    if filehash(linux/'bin/cubediff')!=inputs['programs']['cubediff']:raise ValueError('Different cubediff')
    for name,tag in inputs['comparison'].items():
        if not (a/'tests'/name).exists():continue
        if filehash(a/'tests'/name)!=tag or filehash(root/'tests'/name)!=tag:raise ValueError('Check code changed '+name)
    tools={k:filehash(a/'tests'/k) for k in ('public_images.py','public_cube.py')}
    if any(filehash(root/'tests'/k)!=tag for k,tag in tools.items()):raise ValueError('Compare code changed')
    common=dict(products=signature(product),templates=plan['public_cubes'],source=filehash(Path(__file__)),
                extra=tools,linux=signature(inputs))
    return cases,product,common

def run(root,folder,jobs,include):
    from driver import process
    from data import env
    import re
    cases,products,info=config(root)
    fingerprint=signature(info)
    folder.mkdir(exist_ok=True,parents=True)
    save(folder/'profile.json',info)
    base=env()
    base.update(ISIS_VALIDATION_FIXED_BIN=str(build/'reference-tools'),
        ISIS_VALIDATION_DB=str(out/'etc/SpiceQL/spiceqldb.hdf'),ISIS_SAMPLES=str(out/'samples'),
        PROJ_DATA=str(linux/'share/proj'),GDAL_DATA=str(linux/'share/gdal'),
        OMP_NUM_THREADS='1',PYTHONNOUSERSITE='1',HOME=str(w/'linhome'))
    for k in ('DISPLAY','WAYLAND_DISPLAY','LD_PRELOAD','PYTHONPATH','ISIS_PIXEL_REFERENCES'):base.pop(k,None)
    def one(key):
        c=cases[key]
        file=folder/(key+'.json')
        log=folder/(key+'.log')
        token=signature([fingerprint,c])
        if file.is_file():
            r=read(file)
            if r.get('token')==token and r.get('status')=='PASS':return r
        try:
            with tempfile.TemporaryDirectory(dir=w/'scratch',prefix='u-',ignore_cleanup_errors=True)as wd:
                run=process(c,Path(wd),base,c['reference'],save=log,linux_replay=root/'validation/pixels')
                if run['status']in ('PASS','REVIEW'):
                    evaluate(c,run,products[key],Path(wd),root/'validation/pixels',base,log)
                issues=[n for n,p in run.get('published',{}).items()if p['cubediff']['status'] in ('ERROR','NO_RESULT')]
                if issues:run.update(status='FAIL',reason='cubediff '+issues[0])
            run.pop('observed',None)
            result={k:v for k,v in run.items()if k in ('id','status','pixels','published','seconds','reason','differences')}
        except Exception as ex:
            with log.open('a')as f:f.write(traceback.format_exc())
            result=dict(id=key,status='FAIL',reason=repr(ex)[:345])
        result['token']=token
        save(file,result)
        return result
    queue=sorted([k for k in cases if re.search(include,k)],key=lambda k:-cases[k]['linux_seconds'])
    # Check a breadth of formats before the most expensive pair of registrations.
    first=['T-cubefunc-tan','T-hsv2rgb-default','T-trackextract-32bit','T-isis2fits-default','T-mar10clean-default']
    queue=[k for k in first if k in queue]+[k for k in queue if k not in first]
    if not queue:raise ValueError('No public tests')
    count=collections.Counter()
    rows=[]
    print('Profile',fingerprint,'workflows',len(queue),flush=True)
    with concurrent.futures.ThreadPoolExecutor(max_workers=jobs)as group:
        futures=[group.submit(one,key)for key in queue]
        for i,f in enumerate(concurrent.futures.as_completed(futures),1):
            r=f.result()
            rows.append(r)
            count[r['status']]+=1
            if i<=5 or i%10==0 or i==len(queue)or r['status']!='PASS':
                print(i,len(queue),r['id'],dict(count),r.get('reason','')[:170],summary(rows)['cubediff'],flush=True)
    print(summary(rows),flush=True)
    return int(count['PASS']!=len(queue))

def audit(root,folder):
    cases,products,info=config(root)
    if read(folder/'profile.json')!=info:raise ValueError('Public Linux profile mismatch')
    fingerprint=signature(info)
    records={}
    for k,c in cases.items():
        row=read(folder/(k+'.json'))
        if row.get('token')!=signature([fingerprint,c]) or row.get('id')!=k or row['status']!='PASS':
            raise ValueError('Unconfirmed public Linux product '+k)
        # Recheck coverage, counts, pixel identities, calibration and chosen
        # threshold. Linux comparisons must have passed on this same grid.
        row['observed']=c['reference']
        validate(c,row,products[k])
        from inventory import pixel_consistency
        if pixel_consistency(c['pixels'],row['pixels']):raise ValueError('Invalid primary pixels '+k)
        records[k]=row
    status=summary(records.values())
    if status['images']!=620 or status['cubediff'].get('ERROR') or status['cubediff'].get('NO_RESULT'):
        raise ValueError('Missing cubediff measurements')
    return dict(profile=info,summary=status),records

if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('kit',type=Path)
    p.add_argument('folder',type=Path)
    p.add_argument('--jobs',type=int,default=2)
    p.add_argument('--include',default='.*')
    args=p.parse_args()
    if not __debug__ or os.name=='nt':raise RuntimeError('Use a Linux reference environment')
    sys.exit(run(args.kit.resolve(),args.folder.resolve(),args.jobs,args.include))
