"""Complete the public cube-output checks, including the THEMIS day/night fixture lists.

Add reviewed postprocessing commands without running shell code from makefiles.
A new Linux capture, independent replay and a full sealed preflight are required.
"""
from layout import *
import argparse,collections,concurrent.futures,hashlib,re,shutil,sys,tempfile,time,traceback
sys.path.insert(0,str(a/'tests'))
from inventory import signature
from package_identity import filehash
from replay import save
from official import base,index
from catalog import download
stage=build/'roundtrip'
ids=['I02073004RDR','I02085004RDR','I02086004RDR','I01974008RDR','I02379003RDR']
qub='isis/src/odyssey/unitTestData/'
def read(file):return json.loads(file.read_bytes())

def fetch():
    db=index()
    files={}
    for key in ids:
        p=qub+key+'.QUB'
        meta=db[p]
        if not 0<meta['bytes']<=70000000:raise ValueError(p)
        value=download((p,meta),base)
        files[p]=dict(size=meta['bytes'],sha256=value)
    save(stage/'inputs.json',files)

# Order, header bytes, signedness and byte order come from the corresponding
# seven raw2isis commands, independent of GDAL's interpretation of FITS.
fits={
  '8bit':('isis2fitsTruth4',126,126,2,'unsignedbyte','lsb'),
  'default':('isis2fitsTruth1',126,126,1,'real','msb'),
  'infoAll':('truth',90,14,1,'real','lsb'),
  'manual':('truth',126,126,1,'unsignedword','msb'),
  'multiBand':('truth',640,768,3,'signedword','msb'),
  'noStretch':('truth',126,126,1,'unsignedbyte','msb'),
  'signed16':('truth',640,768,1,'signedword','msb')}

def augment(original,media):
    c={k:v for k,v in original.items()if k not in ('reference','pixels','linux_seconds','windows_timeout')}
    key=c['id']
    steps=list(c['steps'])
    tool=steps[-1][0]
    output=next((s[3:]for s in steps[-1]if s.lower().startswith('to=')),None)
    wanted=[]
    def finish(program,source,dest,*args):
        if not output and tool not in ('vdcomp','mocuncompress'):raise ValueError(key)
        steps.append([program,'from='+source,'to='+dest,*args])
        if dest.endswith('.cub'):wanted.append(dest)
    if tool=='thmbasemap1':
        target={'T-thmbasemap1-dayonly':'I02379003RDR','T-thmbasemap1-nightonly':'I01974008RDR'}[key]
        current=out/'samples'/c['inputs']['input/proc.lis'].removeprefix('@samples@/')
        raw=current.read_text().splitlines()
        expected={'$ISISTESTDATA/'+qub+n+'.QUB'for n in ids+['fake']}
        if set(raw)!=expected or len(raw)!=6:raise ValueError(current)
        lines=['input/'+Path(row).name for row in raw]
        c['write']={'input/proc.lis':'\n'.join(lines)+'\n'}
        c['inputs']={}
        for item,prop in media.items():
            if item not in {qub+o+'.QUB'for o in ids}:raise ValueError(item)
            name=prop['sha256']
            c['inputs']['input/'+Path(item).name]='@samples@/fixtures/'+name[:2]+'/'+name
        wanted.append('output/'+target+'.lev1.cub')
        c['timeout']=1800
    elif tool in ('trackextract','tgocassismos'):
        if key not in ('T-trackextract-32bit','T-trackextract-bandInMiddle','T-tgocassismos-default'):return None
        wanted.append('output/'+('tgocassismos' if tool=='tgocassismos' else 'mosaic')+'_tracking.cub')
    elif tool=='isis2fits':
        name,nx,ny,nb,fmt,order=fits[key.split('-')[-1]]
        finish('raw2isis',output,'output/'+name+'.cub','samples='+str(nx),'lines='+str(ny),
               'bands='+str(nb),'skip=2880','bittype='+fmt,'byteorder='+order)
    elif tool in ('mdis2pds','mdisddr') or key=='T-mdisproc-cdr':
        finish('catlab',output+'.IMG',output+'.pvl')
        finish('pds2isis',output+'.IMG',output+'.cub')
    elif tool=='hirdrgen':
        finish('catlab',output,output[:-4]+'_imglabels.pvl')
        finish('pds2isis',output,output[:-4]+'_reimport.cub')
    elif tool=='hideal2pds':
        dest='output/hideal2pds2hideal'+('10bit' if output=='output/output10.img' else '')+'.cub'
        finish('pds2hideal',output[:-4]+'.lbl',dest)
        for op in c['steps']:
            if op[0]!='hideal2pds':continue
            filename=next(q[3:]for q in op if q.lower().startswith('to='))[:-4]
            steps.append(['@copy',filename+'.lbl',filename+'.pvl'])
    elif tool=='mocuncompress':finish('pds2isis','output/temp.imq','output/mocuncompressTruth.cub')
    elif tool=='vdcomp':finish('vik2isis','output/f387a06.img','output/f387a06.cub')
    elif tool=='hiequal':
        for seq in range(3):
            dest='output/hiequalTruth'+str(seq+1)+'.cub'
            steps.append(['@copy','RED'+str(seq)+'.equ.cub',dest])
            wanted.append(dest)
    else:return None
    if not wanted:raise ValueError('No added image '+key)
    c['steps']=steps
    c['required']=list(dict.fromkeys(c.get('required',[])+wanted))
    return c,wanted

def recipes():
    if not (stage/'initial.json').is_file():
        save(stage/'initial.json',read(out/'tests/plan.json'))
    plan=read(stage/'initial.json')
    media=read(stage/'inputs.json')
    if len(media)!=5:raise ValueError('Expected five THEMIS archives')
    for name,entry in media.items():
        sha=entry['sha256']
        if not re.fullmatch('[a-f0-9]{64}',sha):raise ValueError('Invalid asset')
        origin=w/'official'/name
        if origin.stat().st_size!=entry['size'] or filehash(origin)!=sha:raise ValueError('Bad archive '+name)
        dest=out/'samples/fixtures'/sha[:2]/sha
        dest.parent.mkdir(exist_ok=True,parents=True)
        if not dest.exists():
            with dest.open('xb')as f,origin.open('rb')as g:shutil.copyfileobj(g,f)
        if filehash(dest)!=sha:raise ValueError('Fixture conflict '+name)
    data=index()
    todo={}
    for c in plan['cases']:
        if not c['id'].startswith('T-') or 'source'not in c or c['kind']=='negative':continue
        if c['app'] not in ('thmbasemap1','isis2fits','mdis2pds','mdisddr','mdisproc','hirdrgen',
                             'hideal2pds','mocuncompress','vdcomp','hiequal','tgocassismos','trackextract'):continue
        updated=augment(c,media)
        if not updated:continue
        recipe,names=updated
        for n in names:
            if c['source']+'/truth/'+n[7:] not in data:raise ValueError((c['id'],n))
        todo[c['id']]=(recipe,names)
    if len(todo)!=32 or sum(len(v[1])for v in todo.values())!=34:
        raise ValueError('Check route inventory '+str(sorted(todo)))
    return todo

def capture(todo,jobs,refresh=False):
    from driver import process
    from data import env
    base=env()
    base.update(ISIS_PIXEL_REFERENCES=str(stage/'pixels'),ISIS_VALIDATION_FIXED_BIN=str(build/'reference-tools'),
                ISIS_VALIDATION_DB=str(out/'etc/SpiceQL/spiceqldb.hdf'),ISIS_SAMPLES=str(out/'samples'),
                PROJ_DATA=str(linux/'share/proj'),GDAL_DATA=str(linux/'share/gdal'),PYTHONNOUSERSITE='1',
                OMP_NUM_THREADS='1',HOME=str(w/'linhome'))
    for key in ('DISPLAY','WAYLAND_DISPLAY','PYTHONPATH','LD_PRELOAD'):base.pop(key,None)
    def run(key):
        recipe,wanted=todo[key]
        file=stage/key/'trial.json'
        root=file.parent
        root.mkdir(exist_ok=True)
        sign=signature(recipe)
        if not refresh and file.is_file():
            r=read(file)
            if r['signature']==sign and r['status']=='PASS':return r
        wd=Path(tempfile.mkdtemp(prefix='run-',dir=w/'scratch'))
        try:
            r=process(recipe,wd,base,save=root/'trial.log')
            if r['status']=='PASS'and set(wanted)-r.get('pixels',{}).keys():
                raise RuntimeError('Missing references '+str(set(wanted)-r.get('pixels',{}).keys()))
        except Exception as ex:
            (root/'failure.log').write_text(traceback.format_exc(),encoding='utf8')
            r=dict(id=key,status='FAIL',reason=repr(ex)[:250])
        wd.rename(root/wd.name)
        r.update(work=wd.name,signature=sign)
        save(file,r)
        print(key,r['status'],r.get('seconds'),len(r.get('pixels',{})),r.get('reason','')[:175],flush=True)
        return r
    with concurrent.futures.ThreadPoolExecutor(max_workers=jobs) as pool:
        keys=sorted(todo,key=lambda k:('thmbasemap1' not in k,k))
        counts=collections.Counter(r['status']for r in pool.map(run,keys))
    print(counts,flush=True)
    if counts['PASS']!=len(keys):raise RuntimeError('Inspect capture failures before applying')

def apply(todo):
    from materialize import dump
    from distribution import refs
    import gzip
    plan=read(stage/'initial.json')
    before=refs(plan)
    updates={}
    sources=out/'validation/fixture-sources.json'
    media=read(sources)
    for key,prop in read(stage/'inputs.json').items():
        if key in media and prop!=media[key]:raise ValueError('Source mapping changed')
        media[key]=prop
    for i,old in enumerate(plan['cases']):
        key=old['id']
        if key not in todo:continue
        recipe,wanted=todo[key]
        r=read(stage/key/'trial.json')
        if (r['id']!=key or r['signature']!=signature(recipe) or r['status']!='PASS'
            or any(n not in r['pixels'] for n in wanted)):raise ValueError('Stale or failed '+key)
        if set(old['reference']['files'])-r['reference']['files'].keys():
            raise ValueError('Previous check lost '+key)
        for path,v in old.get('pixels',{}).items():
            if r['pixels'].get(path)!=v:raise ValueError('Prior image changed '+key+' '+path)
        additions=r['pixels'].keys()-old.get('pixels',{}).keys()
        if set(wanted)!=additions:raise ValueError('Unexpected new images '+key+' '+str(additions))
        budget=max(old['windows_timeout'],recipe.get('timeout',900),int(r['seconds']*7+180))
        new=dict(recipe,pixels=r['pixels'],reference=r['reference'],linux_seconds=r['seconds'],windows_timeout=budget)
        plan['cases'][i]=new
        updates[key]={name:r['pixels'][name] for name in wanted}
    after=refs(plan)
    if not before<=after or set(updates)!=set(todo):raise ValueError('Incomplete recipe coverage')
    if sum(map(len,updates.values()))!=34:raise ValueError('Wrong number of new raster checks')
    if read(out/'tests/plan.json') not in (read(stage/'initial.json'),plan):
        raise ValueError('Plan changed during capture. Reconcile changes first.')
    if str(w) in json.dumps(plan) or str(linux) in json.dumps(plan):raise ValueError('Absolute path in reference')
    added=0
    for tag in sorted(after-before):
        rel=Path(tag[:2])/(tag+'.gz')
        source=stage/'pixels'/rel
        dest=out/'validation/pixels'/rel
        if not dest.is_file():
            dest.parent.mkdir(parents=True,exist_ok=True)
            with source.open('rb')as g,dest.open('xb')as h:shutil.copyfileobj(g,h,1024**2)
        with gzip.open(dest,'rb')as g:
            if hashlib.file_digest(g,'sha256').hexdigest()!=tag:raise ValueError('Pixel mismatch '+tag)
        added+=dest.stat().st_size
    dump(sources,media)
    dump(out/'tests/plan.json',plan)
    save(stage/'applied.json',dict(routes=updates,plan=filehash(out/'tests/plan.json'),
        source=filehash(Path(__file__)),added_bytes=added))
    print(len(plan['cases']),'workflows,',len(todo),'extended with',sum(map(len,updates.values())),
          'images,',sum(v['samples']for values in updates.values()for v in values.values()),
          'pixels,',len(after-before),'new streams,',added,'bytes')

def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('--get',action='store_true')
    p.add_argument('--capture',action='store_true')
    p.add_argument('--apply',action='store_true')
    p.add_argument('--refresh',action='store_true')
    p.add_argument('--jobs',type=int,default=3)
    p.add_argument('--include',default='.*')
    args=p.parse_args()
    if os.name=='nt' or not __debug__:raise RuntimeError('Use Linux with assertions')
    if args.get:fetch()
    todo=recipes()
    small={k:v for k,v in todo.items()if re.search(args.include,k)}
    if not small:raise ValueError('No workflows')
    if args.capture:capture(small,args.jobs,args.refresh)
    if args.apply:apply(todo)
if __name__=='__main__':main()
