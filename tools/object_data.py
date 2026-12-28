"""Resolve public input names explicitly used by the original per-class programs."""
from layout import *
from object_build import inventory,object_root
from official import index,base
from catalog import download,listing
from stage import update
import re,sys,concurrent.futures,hashlib

models={
    'mariner10/kernels/spk/MERCURY_MARINER_10_B.bsp': (49152,'39605a57dc40a6d232261fd6707cb8c3'),
    'mariner10/kernels/ck/MERCURY_MARINER_10_B.bc': (69632,'0ab5c6c62c1802399c19b858f87243ce'),
    'base/dems/molaMarsPlanetaryRadius0001.cub': (2141168028,'ad71ceb7cb2745ee3afee6843cdf10f8-256'),
    'hayabusa/kernels/dsk/hay_a_amica_5_itokawashape_v1_0_512q.bds': (155977728,'340223e80f9fa9771b229143432f5e63-19'),
    'rosetta/kernels/ck/ROS_VIRTIS_M_0403_1509_V1.BC': (36848640,'72760841c4c44fc026028796e7690651-5'),
    'rosetta/kernels/ck/RATT_DV_145_01_01_T6_00216.BC': (9530368,'eb4a857fa50d560b15131e824ddbda78-2'),
    'rosetta/kernels/ck/RATT_DV_223_01_01_T6_00302.BC': (11787264,'c4e9db7d3fa817cfcdefe06886857426-2'),
    'rosetta/kernels/dsk/ROS_LU_M003_OSPCLAM_U_V1.BDS': (112265216,'5009254703da79c743e208074ee3e2de-14'),
}
def select():
    db=index()
    choices={}
    missing={}
    for cls,rec in inventory().items():
        p=src.parent/rec['source']
        text=re.sub(r'(?m)^\s*//.*$','',p.read_text(errors='replace'))
        # Upstream XML defaults and input lists often specify different
        # files from the explicit names in the test's C++ translation unit.
        for fixture in sorted(p.parent.rglob('*')):
            if fixture.suffix.lower() in {'.lst','.lis','.pvl','.par','.def','.lbl','.txt','.xml'} and fixture.is_file():
                text+='\n'+fixture.read_text(errors='replace')
        names=set()
        for target in set(re.findall(r'\$ISISTESTDATA/([A-Za-z_0-9+./-]+)',text)):
            key=target.split('+')[0]
            if key in db:
                names.add(key)
                continue
            children=[k for k in db if k.startswith(key+'/') and db[k]['bytes']]
            if children:
                names.update(k for k in children if Path(k).name in text)
            else:missing.setdefault(cls,[]).append(key)
        if cls=='Camera':
            # The ideal sensor labels refer to nine extra test DEMs.
            names.update(k for k in db if re.fullmatch(
                r'isis/src/base/unitTestData/MarsPlanetaryRadius_(flat|(?:45|80)(?:left|right|top|bottom))\.cub',k))
        if cls in ('Chandrayaan2OhrcCamera','Chandrayaan2TmcCamera'):
            folder=src/'tests/data/chandrayaan2'
            for f in folder.glob('*.cub'):
                if f.stem in text:names.add(f.relative_to(src.parent).as_posix())
        if cls=='PolygonTools':names.add('isis/src/base/unitTestData/PolygonTools/unitTest.lab.cub')
        if cls=='Mariner10Camera':names.update('data/'+k for k in models if k.startswith('mariner10/'))
        if cls=='UniversalGroundMap':names.update('data/'+k for k in models if k.startswith('base/'))
        if cls in ('Kernels','NaifDskPlateModel','NaifDskShape') or any(n.endswith(('st_2391934788_v.cub','2392975548_lvl3_0.refl.cub'))for n in names):
            names.add('data/'+next(k for k in models if k.startswith('hayabusa/')))
        if cls=='RosettaVirtisCamera':
            # hasArticulationKernel() checks the file type of available CKs.
            # The name in the cached pointing table by itself is insufficient.
            names.update('data/'+k for k in models if k.startswith('rosetta/kernels/ck/'))
        if any(n.endswith('W20100710T153440162ID30F13.cub')for n in names):
            names.add('data/'+next(k for k in models if k.startswith('rosetta/kernels/dsk/')))
        # Resolve the single list referenced indirectly by test XML even
        # when the cache starts empty. Subsequent reads verify the list.
        serial='isis/src/base/unitTestData/cnet/serialNum.lis'
        if serial in names:
            members={'isis/src/base/unitTestData/cnet/lub'+v+'.tr.cub' for v in
                     ('0661d.213','0692d.213','0915d.080','1039d.080','1070d.080')}
            if not members<=db.keys():raise ValueError('Control network inventory changed')
            names.update(members)
        for name in sorted(names):
            if not name.lower().endswith(('.lis','.lst')):continue
            cached=w/'official'/name
            if not cached.is_file():continue
            text=cached.read_text(errors='replace')
            names.update(k for k in re.findall(r'\$ISISTESTDATA/([A-Za-z_0-9./-]+)',text) if k in db)
        if names:choices[cls]=sorted(names)
    return choices,{k:sorted(v)for k,v in missing.items()}

def fetch(jobs):
    choices,missing=select()
    db=index()
    names=sorted({v for l in choices.values() for v in l})
    size=sum(models[k[5:]][0] if k.startswith('data/') else db[k]['bytes']if k in db else (src.parent/k).stat().st_size for k in names)
    print('Class files',len(names),'MiB',size//2**20,'different tests',len(choices),'missing',missing,flush=True)
    if not jobs:return
    if size>5500*2**20:raise ValueError('Recheck source input volume')
    extensions=set('cub img lbl qub net def pvl bsp bds dat bc ti tsc tls tpc tf xml csv imq tif fit fits org 080 162 213 old ima oldlbl 292 253 278 lis lab cv1 cv2 prt'.split())
    def read(k):
        if k.startswith('data/'):
            name=k[5:]
            count,etag=models[name]
            entry=listing(name.rpartition('/')[0]+'/')[name]
            if entry!={'bytes':count,'etag':etag}:raise ValueError('Review updated mission file '+name)
            tag=download((name,entry))
            return dict(bytes=count,sha256=tag,source='mission',etag=etag)
        file=Path(k)
        if ('..' in file.parts or not re.fullmatch(r'isis/(?:src|tests/data)/[A-Za-z0-9_.+/-]+',k)
            or file.suffix[1:].lower() not in extensions):
            raise ValueError('Check non-fixture '+k)
        if k in db:
            sha=download((k,db[k]),base)
            p=w/'official'/k
        else:
            p=src.parent/k
            if not p.is_relative_to(src/'tests/data/chandrayaan2'):raise ValueError(k)
            with p.open('rb')as s:sha=hashlib.file_digest(s,'sha256').hexdigest()
        return dict(bytes=p.stat().st_size,sha256=sha,source='official' if k in db else 'source')
    with concurrent.futures.ThreadPoolExecutor(jobs) as group:
        futures={group.submit(read,k):k for k in names}
        assets={}
        errors={}
        for fut in concurrent.futures.as_completed(futures):
            key=futures[fut]
            try:assets[key]=fut.result()
            except Exception as e:
                errors[key]=str(e)[:220]
                print('INCOMPLETE',key,errors[key],flush=True)
    if not errors:
        current,unresolved=select()
        if choices!=current or unresolved!=missing:raise ValueError('Review nested upstream lists')
    update(object_root/'public.json',json.dumps(dict(cases=choices,missing=missing,files=assets,errors=errors),sort_keys=True,indent=1)+'\n')
    print('Received',len(assets),'failed',len(errors),flush=True)
    if errors:raise SystemExit(1)
if __name__=='__main__':fetch(4 if '--get' in sys.argv else 0)
