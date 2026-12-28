"""Obtain the reference using actual upstream Linux commands. Never update fixtures in place."""
from layout import *
from data import env
import sys,traceback,re,concurrent.futures,collections,tempfile,argparse
sys.path.insert(0,str(a/'tests'))
from driver import process
from stage import update

def run(cases,group,threads=3,force=False,output_directory=None):
    parent=output_directory or (w/'results'/group)
    scratch=w/'scratch'
    parent.mkdir(exist_ok=True,parents=True)
    scratch.mkdir(exist_ok=True)
    expected=json.loads((build/'test_selected.json').read_text())
    if (build/'more-inputs.json').exists():expected.update(json.loads((build/'more-inputs.json').read_bytes()))
    if group in ('edgeprobe','edgecases','remaining','second','take2','stability','dempairs'):
        from remaining_data import selected
        expected.update(selected())
        if (build/'remaining-inputs.json').exists():expected.update(json.loads((build/'remaining-inputs.json').read_bytes()))
    environment=env()
    environment.update(ISIS_PIXEL_REFERENCES=str(w/'golden'),ISIS_VALIDATION_FIXED_BIN=str(build/'reference-tools'),ISIS_VALIDATION_DB=str(out/'etc/SpiceQL/spiceqldb.hdf'),ISIS_SAMPLES=str(out/'samples'),PROJ_DATA=str(linux/'share/proj'),
            GDAL_DATA=str(linux/'share/gdal'),PYTHONNOUSERSITE='1', OMP_NUM_THREADS='1',HOME=str(w/'linhome'))
    for k in ('PYTHONPATH','DISPLAY','WAYLAND_DISPLAY'):environment.pop(k,None)
    def worker(case):
        label=case['id']
        dst=parent/(label+'.json')
        log=parent/(label+'.log')
        if dst.is_file() and not force:
            old=json.loads(dst.read_bytes())
            if old.get('case')==case:return old
        for name,p in case.get('inputs',{}).items():
            p=Path(p.replace('@samples@',str(out/'samples')).replace('@data@',str(out/'data')))
            if not p.is_file():return {'id':label,'status':'MISSING','app':case['app'],'file':name}
            if p.is_relative_to(w/'official'):
                k=p.relative_to(w/'official').as_posix()
                if p.stat().st_size!=expected[k]['bytes']:return {'id':label,'status':'MISSING','app':case['app'],'file':name}
        with tempfile.TemporaryDirectory(prefix='r-',dir=scratch,ignore_cleanup_errors=True) as d:
            try:
                local=environment
                if case.get('nac_scan'):
                    local=dict(environment,PYTHONPATH=str(build/'reference-tools/parent-ale'))
                if case.get('reference_plugin')=='projected-height':
                    alternate=build/'reference-tools/projection'
                    if not (alternate/'lib/csmplugins/libusgscsm.so').is_file():
                        raise FileNotFoundError('Run projection_reference.py with the fixed PROJ height first')
                    local=dict(environment,ISISROOT=str(alternate))
                r=process(case,Path(d),local,save=log)
            except Exception as e:
                r=dict(id=label,status='EXCEPTION',app=case['app'],reason=str(e)[:500])
                log.write_text(traceback.format_exc())
        r['case']=case
        update(dst,json.dumps(r,ensure_ascii=False,allow_nan=False,indent=1)+'\n')
        print(label,r['status'],r.get('reason','')[:110],flush=True)
        return r
    with concurrent.futures.ThreadPoolExecutor(threads) as pool:results=list(pool.map(worker,cases))
    print(collections.Counter(c['status'] for c in results),len({c['app'] for c in results if c['status']=='PASS'}),'apps passing')
    update(parent/'status.txt',json.dumps([(c['id'],c['status']) for c in results]))
    return results
if __name__=='__main__':
    parser=argparse.ArgumentParser()
    parser.add_argument('group')
    parser.add_argument('--threads',type=int,default=3)
    parser.add_argument('--force',action='store_true')
    parser.add_argument('--filter',default='.*')
    parser.add_argument('--retry',action='store_true')
    parser.add_argument('--strengthen',action='store_true')
    parser.add_argument('--pixels',action='store_true')
    args=parser.parse_args()
    cases=json.loads((build/(args.group+'_cases.json')).read_text())
    if args.pixels:
        def needs_pixels(c):
            f=w/'results'/args.group/(c['id']+'.json')
            if not f.exists():return False
            r=json.loads(f.read_bytes())
            if r['status']!='PASS':return False
            files=r['reference']['files']
            return any('raster' in entry and name not in r.get('pixels',{}) for name,entry in files.items())
        cases=[c for c in cases if needs_pixels(c)]
        args.force=True
    if args.strengthen:
        def limited(c):
            f=w/'results'/args.group/(c['id']+'.json')
            if not f.exists():return False
            r=json.loads(f.read_bytes())
            if r['status']!='PASS':return False
            observed=r['reference']
            return (c!=r.get('case') or (not observed['stdout'] and all(len(v)<=1 for v in observed['files'].values())))
        cases=[c for c in cases if limited(c)]
        args.force=True
    if args.retry:
        def revisit(c):
            p=w/'results'/args.group/(c['id']+'.json')
            return not p.exists() or json.loads(p.read_bytes()).get('status')!='PASS'
        cases=[c for c in cases if revisit(c)]
        args.force=True
    run([c for c in cases if re.search(args.filter,c['id'])],args.group,args.threads,args.force)
