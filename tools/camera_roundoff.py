"""Measure image/ground closure for Clipper EIS pushbroom and Dawn VIR.

These extra campt calls do not replace the original camera assertions. CSV
output has less precision than the doubles in GoogleTest. Independently send
both the upstream angles and the angles from the failing diagnostics through
the inverse camera. No image resampling is done here.
"""
import csv,hashlib,json,math,os,re,shutil,subprocess,sys,tempfile,zipfile
from pathlib import Path
WIN=os.name=='nt'
POINTS={'Nac':[(1,1),(1,1000),(4096,1000),(4096,1)],
        'Wac':[(2130,30),(2130,2030),(3580,1024),(544,1024)],
        'Vir':[(130,26),(134,26),(130,30),(134,30),(128,29)]}
# Expected coordinates of the three investigated points in upstream source.
# Preserve the source precision all the way to campt's input file.
REF={'Nac':(1,'-11.765071602269636','65.449731697384934'),
     'Wac':(2,'-48.907947401273326','45.124328413917269'),
     'Vir':(4,'10.0318264323263371','272.0561372647773055')}
GROUP='ClipperPushBroomCameraTests'
def load(path):return json.loads(path.read_bytes())
def sha(path):
    with path.open('rb')as f:return hashlib.file_digest(f,'sha256').hexdigest()
def key(name):return 'ClipperPbCube.ClipperPushBroomCamera'+name+'Test'
def source(kit,cam):
    if cam=='Vir':
        refs=load(kit/'validation/class-index.json')['cases']['DawnVirCamera']['media']
        (name,meta),=refs.items()
        return name,meta['sha256'],kit/meta['path']
    name='data/clipper/Clipper'+cam+'Pb.cub'
    return name,load(kit/'validation/cpp-data.json')['sources'][name],None

def diagnostic(cam,message):
    expected=float(REF[cam][1])
    if cam=='Vir':
        match=re.fullmatch(r'Latitude off by:\s*([0-9.eE+-]+)',message.strip())
        if not match:raise ValueError('Different Dawn latitude diagnostic')
        offset=float(match[1])
        # This offset was printed by the class test with 16 decimal places.
        return dict(reference=expected,observed_approx=expected+offset,
                    difference=offset,threshold=6e-12,unit='degrees')
    match=re.search(r'cam->UniversalLatitude\(\)\s+Which is:\s*([0-9.eE+-]+)\s+([0-9.eE+-]+)',message)
    if not match or float(match[2])!=expected:raise ValueError('Unexpected '+cam+' coordinates')
    value=float(match[1])
    return dict(reference=expected,observed=value,difference=value-expected,unit='degrees',
                ulps=abs(value-expected)/math.ulp(expected))
def host_messages(kit):
    issues=load(kit/'validation/cpp-linux.json')['groups'][GROUP]['issues']
    with zipfile.ZipFile(kit/'validation/class-linux.zip')as z:
        text=json.loads(z.read('DawnVirCamera.json'))['text']
    return dict(Vir=next(line for line in text.splitlines()if line.startswith('Latitude off by:')),
                **{cam:issues[key(cam)]for cam in ('Nac','Wac')})
def ground_pair(cam,info):
    return [[REF[cam][1],REF[cam][2]],
            [repr(info['observed_approx'] if cam=='Vir' else info['observed']),REF[cam][2]]]

def run(tool,env,folder,cam,mode,points):
    (folder/'points.txt').write_bytes(''.join(f'{x},{y}\n'for x,y in points).encode('ascii'))
    base=mode.lower()
    cmd=[str(tool),'from='+cam+'.cub','to='+base+'.csv','format=flat','usecoordlist=yes',
         'coordlist=points.txt','coordtype='+base]
    reply=subprocess.run(cmd,cwd=folder,env=env,stdout=subprocess.PIPE,stderr=subprocess.STDOUT,timeout=180)
    if reply.returncode:raise RuntimeError(reply.stdout.decode(errors='replace')[-700:])
    with (folder/(base+'.csv')).open('r',newline='',encoding='utf-8-sig')as f:rows=list(csv.DictReader(f))
    if len(rows)!=len(points):raise ValueError('Missing point '+cam)
    props=('Sample','Line','PlanetocentricLatitude','PositiveEast360Longitude')
    for row in rows:
        if row['Error'].upper()!='NULL':raise ValueError((cam,mode,row['Error']))
        if not all(math.isfinite(float(row[k]))for k in props):raise ValueError('Non-finite point')
    return [[row[k] for k in props]for row in rows]

def probe(kit,dest):
    sys.path.insert(0,str(kit/'tests'))
    messages=host_messages(kit)
    results={}
    with tempfile.TemporaryDirectory(prefix='eis-',ignore_cleanup_errors=True)as t:
        work=Path(t)
        if WIN:
            from run_suite import environment
            handle=os.add_dll_directory(str(kit/'bin'))
            env=environment(work,True)
            tool=kit/'bin/campt.exe'
            lib=kit/'bin/isis.dll'
        else:
            env=dict(os.environ,ISISDATA=(kit/'data').as_posix(),HOME=str(work),
                     TEMPORARY=str(work),SPICEQL_CACHE_DIR=str(work/'cache'))
            env.pop('LD_PRELOAD',None)
            tool=Path(env['ISISROOT'])/'bin/campt'
            lib=Path(env['ISISROOT'])/'lib/libisis.so'
        for cam,points in POINTS.items():
            folder=work/cam
            folder.mkdir()
            sample=folder/(cam+'.cub')
            item,digest,original=source(kit,cam)
            if original:shutil.copyfile(original,sample)
            else:
                with zipfile.ZipFile(kit/'validation/cpp-data.zip')as z,z.open(item)as i,sample.open('wb')as o:
                    shutil.copyfileobj(i,o)
            if sha(sample)!=digest:raise ValueError('Changed cube '+cam)
            image=run(tool,env,folder,cam,'image',points)
            anchors=ground_pair(cam,diagnostic(cam,messages[cam]))
            ground=run(tool,env,folder,cam,'ground',[r[2:] for r in image]+anchors)
            results[cam]=dict(item=item,sha256=digest,points=points,image=image,ground=ground,anchors=anchors)
            print(cam,len(image),len(ground),'closure',residuals(results[cam]),flush=True)
    summary=dict(build=load(kit/'release.json')['id'],script=sha(Path(__file__)),program=sha(tool),
                 library=sha(lib),images=results,platform='wine' if WIN else 'linux')
    dest.write_text(json.dumps(summary,allow_nan=False,indent=1)+'\n',encoding='utf8')

def difference(point1,point2):
    return [float(x)-float(y)for x,y in zip(point1[:2],point2[:2],strict=True)]
def residuals(data):
    return [difference(r,p)for r,p in zip(data['ground'][:-2],data['points'],strict=True)]

def measure(run,kit,program,lib,platform,messages):
    if (run['build']!=load(kit/'release.json')['id'] or run['program']!=program or run['library']!=lib or
        run['script']!=sha(Path(__file__)) or run['platform']!=platform or run['images'].keys()!=POINTS.keys()):
        raise ValueError('Camera diagnostic does not correspond to this build')
    for cam,xy in POINTS.items():
        data=run['images'][cam]
        item,digest,_=source(kit,cam)
        if (data['sha256']!=digest or data['item']!=item or data['points']!=list(map(list,xy))
            or data['anchors']!=ground_pair(cam,diagnostic(cam,messages[cam])) or
            len(data['ground'])!=len(xy)+2 or len(data['image'])!=len(xy)):
            raise ValueError('Different input coordinates for '+cam)
        for pt in data['ground']+data['image']:
            if len(pt)!=4 or not all(math.isfinite(float(v))for v in pt):
                raise ValueError('Bad camera coordinate tuple')
        for sample,pt in zip(xy,data['image'],strict=True):
            if any(abs(v)>1e-6 for v in difference(pt,sample)):raise ValueError('Unexpected forward sample')
        data['closure_pixels']=residuals(data)
        data['latitude_shift_pixels']=difference(data['ground'][-1],data['ground'][-2])

def maxima(rows):
    return [max(abs(r[i])for r in rows) for i in (0,1)]

def audit(kit,folder,suffix,rows):
    pair={osname:load(folder/('camera'+suffix+'-'+osname+'.json'))for osname in ('linux','wine')}
    msgs=host_messages(kit)
    ledger=load(kit/'validation/linux-replay.json')['inputs']['programs']
    measure(pair['linux'],kit,ledger['campt'],ledger['libisis.so'],'linux',msgs)
    measure(pair['wine'],kit,sha(kit/'bin/campt.exe'),sha(kit/'bin/isis.dll'),'wine',msgs)
    summary={}
    for cam in POINTS:
        linux=pair['linux']['images'][cam]
        win=pair['wine']['images'][cam]
        if cam=='Vir':
            original=rows['OBJ-DawnVirCamera']['details']['upstream']
            note=original.get('first',{}).get('observed','')
            active=original['status']
        else:
            original=rows['CPP-'+GROUP]
            note=original.get('issues',{}).get(key(cam),'')
            active=original['cpp'][key(cam)]
        addr=REF[cam][0]
        baseline=diagnostic(cam,msgs[cam])
        observed=diagnostic(cam,note) if 'Latitude off by:' in note or 'cam->UniversalLatitude()' in note else None
        summary[cam]=dict(pixel=POINTS[cam][addr],linux=baseline,preflight=observed,preflight_status=active,
            same_diagnostic=observed==baseline,
            forward_max_degrees=maxima([difference(r[2:],p[2:])for r,p in zip(win['image'],linux['image'],strict=True)]),
            inverse_max_pixels=maxima([difference(r,p)for r,p in zip(win['ground'],linux['ground'],strict=True)]),
            linux_closure_max_pixels=maxima(linux['closure_pixels']),
            wine_closure_max_pixels=maxima(win['closure_pixels']),
            wine_latitude_shift_pixels=win['latitude_shift_pixels'])
    return dict(scope='Separate campt calls, 13 image points from ClipperPushBroomCameraTests.cpp and DawnVirCamera/unitTest.cpp. Inverse uses CSV-printed angles. Last two ground rows per camera hold longitude fixed while varying latitude from upstream to the Linux diagnostic. Dawn latitude reconstructed from the printed offset. All pixel deltas are [sample,line]. Angles are planetocentric latitude and east-positive 0-360 longitude. Printed zero does not imply bitwise equivalence. Keep original test verdicts.',
                columns=['Sample','Line','PlanetocentricLatitude','PositiveEast360Longitude'],
                points=sum(map(len,POINTS.values())),summary=summary,runs=pair)

def report(results):
    summary=results['summary']
    def peak(kind):
        return max(abs(v)for item in summary.values()for v in item[kind])
    return [
        f"Clipper 两台推扫相机与 Dawn VIR 的三处纬度断言中，Wine 和 Linux 有 {sum(v['same_diagnostic']for v in summary.values())} 处报告相同偏差。保留原判定。",
        f"另外用 campt 做 {results['points']} 个像点的往返验证，行或列最大偏差为 Linux {peak('linux_closure_max_pixels'):.6g} 像素、Wine {peak('wine_closure_max_pixels'):.6g} 像素。",
        f"将三个参考纬度替换为 Linux 诊断值并固定经度，Wine 反算行或列的最大变化为 {peak('wine_latitude_shift_pixels'):.6g} 像素。按 campt 的文本精度计算，详见 data-controls.json 中的 camera_roundoff。"]

if __name__=='__main__':
    probe(Path(sys.argv[1]).resolve(),Path(sys.argv[2]).resolve())
