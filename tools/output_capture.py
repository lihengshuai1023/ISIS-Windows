"""Rerun Linux input recipes for raw exports, networks, files with only an
existence check, row-count-only CSVs and structural checks lacking other controls. Capture original products in a local diagnostic tree. Do not
modify the reference workflows or write back to the packaged inputs.
"""
from layout import a,w,out,build,linux
import argparse,collections,concurrent.futures,json,os,re,shutil,sys,tempfile,traceback
from pathlib import Path
sys.path.insert(0,str(a/'tests'))
from inventory import signature,readplan
from package_identity import filehash
from public_control import read,links
from driver import process,below
from replay import save

def selection(plan):
    from text_routes import prepare
    additional=prepare(plan)
    by_id={}
    for c in plan['cases']:
        elsewhere={x.get('path')for x in additional.get(c['id'],{}).values()}
        names=[k for k,x in c.get('reference',{}).get('files',{}).items()
               if x=={'written':True} or k.lower().endswith(('.raw','.net'))
               or set(x)=={'written','rows'}
               or k not in elsewhere and set(x.get('content',{}))in ({'root','tags'},{'blocks','keys'})]
        if not names:continue
        if (any(c.get(k) for k in ('nac_scan','reference_plugin','stable_warp','dem_oracle','dem_pair'))
                or c.get('reference_fix')not in (None,'isisexport')):
            raise ValueError('Nonstandard reference '+c['id'])
        by_id[c['id']]=(c,sorted(names))
    if len(by_id)!=92 or sum(len(v[1])for v in by_id.values())!=138:raise ValueError('Recheck output inventory')
    return by_id

def profile():
    q=read(build/'replay/reference-profile.json')
    for k,v in q['comparison'].items():
        for base in ('tools','tests'):
            path=a/base/k
            if path.is_file() and filehash(path)!=v:raise ValueError('Stale '+k)
    if filehash(linux/'bin/cnetbin2pvl')!=q['programs']['cnetbin2pvl']:raise ValueError('Changed network reader')
    return dict(replay=signature(q),source=filehash(Path(__file__)),
                amended_export=filehash(build/'reference-tools/isisexport'),route_tool=filehash(a/'tools/text_routes.py'),
                inventory=filehash(build/'public-truth/inventory.json'))

def locations(plan):
    index=read(build/'public-truth/inventory.json')['files']
    lookup=links(plan)
    answer={}
    for path,item in index.items():
        if len(lookup.get(path,[]))!=1:continue
        recipe,name=lookup[path][0]
        answer[recipe['id'],name]=dict(key=path,**item)
    return answer

def companion(name):
    if name in ('label.xml','product.xml','cassis.xml'):return Path(name).with_suffix('.cub').name

def valid_file(folder,name,item):
    path=below(folder,name)
    return (path.is_file() and not path.is_symlink() and path.stat().st_size==item['bytes']
            and filehash(path)==item['sha256'])

def valid_capture(folder,name,item):
    linked=companion(name)
    return (valid_file(folder,name,item) and bool(linked)==('companion'in item)
            and (not linked or valid_file(folder,linked,item['companion'])))

def capture(root,dest,jobs):
    from data import env
    plan,_=readplan(root)
    task=selection(plan)
    by_file=locations(plan)
    meta=profile()
    dest.mkdir(exist_ok=True,parents=True)
    save(dest/'profile.json',meta)
    base=env()
    base.update(ISIS_VALIDATION_FIXED_BIN=str(build/'reference-tools'),
        ISIS_VALIDATION_DB=str(out/'etc/SpiceQL/spiceqldb.hdf'),ISIS_SAMPLES=str(out/'samples'),
        PROJ_DATA=str(linux/'share/proj'),GDAL_DATA=str(linux/'share/gdal'),
        OMP_NUM_THREADS='1',PYTHONNOUSERSITE='1',HOME=str(w/'linhome'))
    for k in ('DISPLAY','WAYLAND_DISPLAY','LD_PRELOAD','PYTHONPATH','ISIS_PIXEL_REFERENCES'):base.pop(k,None)
    def one(key):
        c,names=task[key]
        if not re.fullmatch(r'[A-Za-z0-9_-]+',key):raise ValueError(key)
        folder=dest/key
        folder.mkdir(exist_ok=True)
        stamp=signature([meta,c,names])
        data=folder/'record.json'
        if data.is_file():
            item=read(data)
            if (item.get('token')==stamp and item.get('status')=='PASS' and sorted(item['files'])==names
                and all(valid_capture(folder,k,v)
                        for k,v in item['files'].items())):return item
        log=folder/'run.log'
        record=dict(id=key,token=stamp,status='FAIL',files={})
        try:
            with tempfile.TemporaryDirectory(dir=w/'scratch',prefix='file-',ignore_cleanup_errors=True) as wd:
                work=Path(wd)
                r=process(c,work,base,c['reference'],save=log,linux_replay=root/'validation/pixels')
                if r['status']!='PASS':raise ValueError(r.get('reason','Linux comparison did not pass'))
                for name in names:
                    path=below(work,name)
                    file=below(folder,name)
                    if path.is_symlink() or not path.is_file():raise ValueError('Missing file '+name)
                    file.parent.mkdir(exist_ok=True,parents=True)
                    shutil.copyfile(path,file)
                    sha=filehash(path)
                    if filehash(file)!=sha:raise ValueError('Capture failed '+name)
                    data_item=dict(sha256=sha,bytes=path.stat().st_size)
                    extra=companion(name)
                    if extra:
                        if extra not in c.get('pixels',{}):raise ValueError('Unchecked companion '+extra)
                        product=below(work,extra)
                        if product.is_symlink() or not product.is_file():raise ValueError('Missing companion '+extra)
                        data_item['companion']=dict(sha256=filehash(product),bytes=product.stat().st_size)
                        shutil.copyfile(product,below(folder,extra))
                        if not valid_capture(folder,name,data_item):raise ValueError('Bad companion '+extra)
                    source=by_file.get((key,name))
                    if source:data_item['source']=source['key']
                    record['files'][name]=data_item
                record.update(status='PASS',seconds=r['seconds'])
        except Exception as error:
            with log.open('a')as fp:fp.write(traceback.format_exc())
            record.update(reason=repr(error)[:300])
        save(data,record)
        return record
    queue=sorted(task,key=lambda k:-task[k][0]['linux_seconds'])
    counts=collections.Counter()
    n=0
    with concurrent.futures.ThreadPoolExecutor(max_workers=jobs)as pool:
        tasks=[pool.submit(one,key)for key in queue]
        for i,future in enumerate(concurrent.futures.as_completed(tasks),1):
            row=future.result()
            counts[row['status']]+=1
            n+=len(row['files'])
            if i<8 or i%10==0 or i==len(queue) or row['status']!='PASS':
                print(i,len(queue),row['id'],n,dict(counts),row.get('reason',''),flush=True)
    return int(counts['PASS']!=len(queue))

def check(plan,dest):
    meta=profile()
    if read(dest/'profile.json')!=meta:raise ValueError('Different output profile')
    by_file=locations(plan)
    cases={}
    for key,(c,names)in selection(plan).items():
        row=read(dest/key/'record.json')
        if (row['id']!=key or row['status']!='PASS' or row['token']!=signature([meta,c,names])
            or sorted(row['files'])!=names):raise ValueError('Incomplete file coverage '+key)
        for name,item in row['files'].items():
            if not valid_capture(dest/key,name,item):raise ValueError('File changed '+name)
            source=by_file.get((key,name),{})
            if item.get('source')!=source.get('key'):raise ValueError('Different public file '+name)
        cases[key]=row
    return meta,cases,by_file

if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('kit',type=Path)
    p.add_argument('dest',type=Path)
    p.add_argument('--jobs',type=int,default=2)
    args=p.parse_args()
    sys.exit(capture(args.kit.resolve(),args.dest.resolve(),args.jobs))
