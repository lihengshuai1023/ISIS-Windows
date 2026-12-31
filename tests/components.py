"""Run heavy native libraries in a private child so a failure does not erase the rest."""
import sys,os,json,hashlib,subprocess,ctypes,math,struct,re
from pathlib import Path
root=Path(os.environ['ISISROOT'])
data=Path(os.environ['ISISDATA'])
bin=root/'bin'
samples=Path(os.environ['ISIS_SAMPLES'])
def require(condition,detail):
    if not condition:raise RuntimeError(detail)
def call(exe,*args):
    cmd=[str(bin/(exe+'.exe')),*args]
    proc=subprocess.run(cmd,stdin=subprocess.DEVNULL,stdout=subprocess.PIPE,stderr=subprocess.STDOUT,timeout=2400 if 'findFeaturesSegment.py' in str(cmd) else 160)
    text=proc.stdout.decode('utf8','replace')
    print(exe,proc.returncode,text[-(700 if proc.returncode==0 else 8000):],flush=True)
    require(proc.returncode==0,exe+' exit '+str(proc.returncode))
    return text
def supervisor_check():
    import time
    sys.path.insert(0,str(root/'tests'))
    from driver import run_process
    cmd=[str(bin/'python.exe'),'-B','-I','-c',
         'import subprocess,sys,time; child=subprocess.Popen([sys.executable,"-B","-I","-c","import time;time.sleep(30)"]);print("parent-ready",flush=True);time.sleep(30)']
    r=run_process(cmd,Path.cwd(),os.environ.copy(),6)
    require(r['exit']==-10001 and 'TIMEOUT' in r['text'],'Timeout was not reported')
    require('parent-ready' in r['text'] and r['seconds']<22,'Subprocess tree did not time out promptly')
    r=run_process([str(bin/'python.exe'),'-B','-I','-c','print(5+37)'],Path.cwd(),os.environ.copy(),35)
    require(r['exit']==0 and r['text'].strip()=='42','Could not run a subsequent command')
    return {'timeout_detected':True,'next_command':42}

def rotations(lib):
    # This runs in the private CHECK-angles process. Verify that ordinary
    # commands can use the CRT and that switching affects every hooked call.
    names=('sin','cos','tan','asin','acos','atan','atan2','hypot')
    direct={}
    dispatch={}
    runtime=ctypes.CDLL('ucrtbase.dll')
    require(not lib.angle_precise_rotations(),'Unexpected rotation override in ordinary process')
    for name in names:
        native=getattr(runtime,name)
        direct[name]=getattr(lib,'angle_'+name)
        dispatch[name]=getattr(lib,'angle_rotation_'+name)
        n=2 if name in ('atan2','hypot') else 1
        for f in (native,direct[name],dispatch[name]):
            f.argtypes=[ctypes.c_double]*n
            f.restype=ctypes.c_double
        for x in (-1.,-0.25,-0.,0.,0.75,1.):
            args=[x,-1.25][:n]
            require(dispatch[name](*args).hex()==native(*args).hex(),'CRT dispatch '+name)
    import threading
    lib.angle_local_rotations.argtypes=[ctypes.c_int]
    state=[]
    def thread_scope():
        state.extend([lib.angle_precise_rotations(),lib.angle_local_rotations(1),
                      lib.angle_precise_rotations(),lib.angle_local_rotations(0)])
    require(lib.angle_local_rotations(1)==0 and lib.angle_local_rotations(1)==1,'Local rotation state')
    t=threading.Thread(target=thread_scope)
    t.start()
    t.join()
    require(state==[0,0,1,1] and lib.angle_precise_rotations()==1 and lib.angle_local_rotations(0)==1
            and not lib.angle_precise_rotations(),'Rotation state crossed a thread boundary')
    lib.angle_enable_rotations.restype=None
    lib.angle_enable_rotations()
    require(lib.angle_precise_rotations()==1,'Failed to enable rotation arithmetic')
    for name in names:
        f=dispatch[name]
        for x in (-0.97,-0.,0.,0.423):
            args=[x,-0.46][:len(f.argtypes)]
            require(f(*args).hex()==direct[name](*args).hex(),'Rotation dispatch '+name)
    require(dispatch['asin'](-0.).hex()==(-0.).hex() and dispatch['hypot'](-0.,-0.).hex()==0.0.hex(),
            'Unexpected sign of zero')
    require(math.isnan(dispatch['acos'](1.5)) and math.isnan(dispatch['asin'](-2.)) and
            math.isinf(dispatch['hypot'](math.inf,3.)),'Invalid out-of-domain behaviour')
    rows=json.loads((root/'tests/rotation-reference.json').read_bytes())['records']
    require(len(rows)==10550,'Incomplete rotation reference')
    steps={}
    for name,*row in rows:
        *args,expected=map(float.fromhex,row)
        value=dispatch[name](*args)
        require(math.isfinite(value) and math.nextafter(expected,-math.inf)<=value<=math.nextafter(expected,math.inf),
                f'Rotation error at {name}{args}, got {value.hex()} expected {expected.hex()}')
        steps[name]=steps.get(name,0)+int(value!=expected)
    return dict(values=len(rows),one_step=steps,ordinary=True,enabled=True)

def angles():
    lib=ctypes.CDLL(str(bin/'isisangles.dll'))
    functions=[]
    for name in ('sin','cos','tan','atan','atan2'):
        f=getattr(lib,'angle_'+name)
        f.argtypes=[ctypes.c_double]*(2 if name=='atan2' else 1)
        f.restype=ctypes.c_double
        functions.append(f)
    for x in (0.0,-0.0):
        for f in (functions[0],functions[2],functions[3]):
            require(f(x).hex()==x.hex(),'Lost a signed zero')
        require(functions[1](x)==1 and functions[4](x,-1.0)==math.copysign(math.pi,x),'Axis error')
    records=json.loads((root/'tests/angle-reference.json').read_bytes())['records']
    require(len(records)>=4000,'Incomplete camera angle test data')
    errors=0
    for row in records:
        x,y,*expected=map(float.fromhex,row)
        got=[f(x) for f in functions[:4]]+[functions[4](x,y)]
        for actual,want in zip(got,expected,strict=True):
            if actual!=want:
                errors+=1
                require(math.isfinite(actual) and math.nextafter(want,-math.inf)<=actual<=math.nextafter(want,math.inf),
                        'Angle exceeds one adjacent binary64 step at '+str(x))
    return {'values':5*len(records),'one_step':errors,'fma':bool(lib.angle_fma()),'signed_zero':True,
            'rotations':rotations(lib)}

def plugins():
    lib=ctypes.CDLL(str(bin/'isis.dll'))
    names=json.loads((root/'tests/plan.json').read_bytes())['routines']
    missing=[n for n in names if not getattr(lib,n,None)]
    require(len(names)==107 and not missing,'Missing symbols '+str(missing))
    return {'resolved':len(names)}
def bindings():
    sys.path.insert(0,str(root/'tests'))
    from binding_trials import run as binding_checks
    native=binding_checks(root)
    import spiceypy as sp, numpy, ale, kalasiris
    import astroset
    from isiscore import isiscore
    from osgeo import gdal
    require(sp.vnorm([3.,4.,0.])==5.,'CSPICE vnorm')
    require(sp.tkvrsn('TOOLKIT').startswith('CSPICE_'),'CSPICE version')
    x=isiscore.DoubleVector()
    x.push_back(1.25)
    require(x[0]==1.25,'isiscore numeric vector')
    ui=astroset.UserInterfaceFromList((bin/'xml/stats.xml').as_posix(),['from=scene.cub','format=pvl'])
    require(str(ui.GetString('FORMAT')).lower()=='pvl','astroset parameters')
    image=samples/'upstream/photomet/cropped.cub'
    ds=gdal.Open(str(image))
    require(ds and ds.RasterXSize==100 and ds.RasterYSize==100,'GDAL read')
    result=kalasiris.stats(from_=str(image),to='report.pvl')
    require(Path('report.pvl').stat().st_size>10,'kalasiris subprocess')
    return {'toolkit':sp.tkvrsn('TOOLKIT'),'gdal':gdal.VersionInfo(),'ale':ale.__version__,'numpy':numpy.__version__,
            'native':native}
def spiceql(live):
    import pyspiceql as q
    if not live:
        q.create_database(['mro'])
        require((Path(os.environ['SPICEQL_CACHE_DIR'])/'spiceqldb.hdf').stat().st_size>100,'No local kernel index')
    args=(['mro'],['ck','spk'],217189064.2,217189065.0,['reconstructed'],['reconstructed'],live)
    output,hit=q.searchForKernelsets(*args)
    print('Kernels',hit,flush=True)
    for kind,expected in [('ck','mro_sc_psp_061114_061120.bc'),('spk','mro_psp1_ssd_mro110c.bsp')]:
        require(hit and hit.get(kind) and expected in [Path(k).name for k in hit[kind]],'Unexpected '+kind+' '+str(hit)[:400])
        require(hit.get('mro_'+kind+'_quality')=='reconstructed','Wrong quality '+kind)
    return hit
def drive_letters():
    # Exercise native drive-qualified ISIS parameters in addition to the
    # relative path used for the ordinary Linux calculator comparison.
    import csv,shutil
    plan=json.loads((root/'tests/plan.json').read_bytes())
    case=next(c for c in plan['cases']if c['id']=='S-miner-calculator')
    # The Hayabusa2 manual name differs from the installed binary name.
    helptext=subprocess.run([os.environ['COMSPEC'],'/d','/c','hyb2oncal.cmd','-help'],
                       stdin=subprocess.DEVNULL,stdout=subprocess.PIPE,stderr=subprocess.STDOUT,timeout=120)
    require(helptext.returncode==0 and all(re.search(rb'(?im)^\s*'+name+rb'\s*=',helptext.stdout)
                 for name in (b'FROM',b'TO',b'CONFIG')),'Missing hyb2oncal manual alias')
    inputs=Path.cwd()/'csv_input'
    inputs.mkdir()
    for name,value in case['inputs'].items():
        require(value.startswith('@samples@/') and name in ('calculator_data.csv','calculator_test.conf'),'Bad CSV input')
        shutil.copyfile(samples/value.partition('/')[2],inputs/name)
    expected=case['reference']['files']['output/calculator_test.csv']
    outputs=[]
    config='config=csv_input/calculator_test.conf'
    for label,display in [('relative',lambda p:p.name),('forward',lambda p:p.as_posix()),('native',str)]:
        out=Path.cwd()/('csv_'+label)
        out.mkdir()
        call('isisminer',config,'parameters=inputdir:'+display(inputs)+'@outputdir:'+display(out))
        path=out/'calculator_test.csv'
        outputs.append(path.read_bytes())
        with path.open(encoding='utf8',newline='')as f:rows=list(csv.reader(f))
        require(len(rows)==expected['rows'],'Read the wrong CSV calculator output')
        for idx,number in expected['csv'].items():
            i,j=map(int,idx.split('/'))
            require(float(rows[i][j])==number,'Wrong result at '+idx)
    require(len(set(outputs))==1,'Changing the drive path changed the CSV')
    invalid=subprocess.run([str(bin/'isisminer.exe'),config,'parameters=inputdir:bad:keyword@outputdir:.'],
               stdin=subprocess.DEVNULL,stdout=subprocess.PIPE,stderr=subprocess.STDOUT,timeout=120)
    require(invalid.returncode!=0 and b'Ill-formed PARAMETERS' in invalid.stdout,'Invalid argument accepted')
    return dict(manual_alias='hyb2oncal',path_styles=len(outputs),values_per_file=len(expected['csv']),rejected_invalid=True,
                sha256=hashlib.sha256(outputs[0]).hexdigest())

def fscheck():
    import shutil
    shutil.copyfile(samples/'upstream/photomet/cropped.cub','scene.cub')
    call('cubeatt','from=scene.cub','to=roundtrip.cub+Real')
    call('stats','from=roundtrip.cub','to=report.pvl')
    from osgeo import gdal
    import numpy as np
    a=gdal.Open('scene.cub').ReadAsArray()
    b=gdal.Open('roundtrip.cub').ReadAsArray()
    good=np.isfinite(a)&(np.abs(a)<1e30)
    require(good.any() and np.allclose(a[good],b[good],rtol=1e-6,atol=1e-6),'Round trip changed DN values')
    # Independently compiled or renamed programs can carry their XML next
    # to the EXE, including under a path with spaces. The installed stats
    # above exercises the original central bin/xml lookup.
    side=Path('本地 程序').resolve()
    side.mkdir()
    name='sidecar'
    require(not (bin/'xml'/(name+'.xml')).exists(),'Central XML would mask the adjacent XML test')
    exe=side/(name+'.exe')
    shutil.copyfile(bin/'stats.exe',exe)
    shutil.copyfile(bin/'xml/stats.xml',side/(name+'.xml'))
    proc=subprocess.run([str(exe),'from=roundtrip.cub','to=side.pvl'],stdin=subprocess.DEVNULL,
                        stdout=subprocess.PIPE,stderr=subprocess.STDOUT,timeout=160)
    require(proc.returncode==0,'Adjacent XML lookup failed '+str(proc.stdout[-400:]))
    def numbers(p):
        return re.findall(r'^\s*(Minimum|Maximum|Average|ValidPixels)\s*=\s*([-0-9.Ee+]+)',
            Path(p).read_text(encoding='utf8',errors='replace'),re.M)
    n=numbers('side.pvl')
    require(len(n)>=4 and n==numbers('report.pvl') and int(dict(n)['ValidPixels'])==int(good.sum()),
            'Adjacent XML and installed statistics differ')
    facts={'pixels':int(good.sum()),'drive_letters':drive_letters(),'adjacent_xml':True,'central_xml':True}
    control=json.loads((root/'tests/plan.json').read_bytes()).get('optional_io')
    if control:
        sys.path.insert(0,str(root/'tests'))
        import optional_io
        results=optional_io.run(root,Path.cwd()/'options',os.environ.copy())
        facts['optional_io']={'measurements':results,'comparison':optional_io.compare(control,results)}
    return facts
def unicode():
    import shutil
    folder=Path('测试 数据')
    folder.mkdir()
    src=samples/'upstream/photomet/cropped.cub'
    path=folder/'月面 观测.cub'
    shutil.copyfile(src,path)
    result=folder/'输出 数据.cub'
    report=folder/'统计 结果.pvl'
    call('cubeatt','from='+str(path),'to='+str(result))
    call('stats','from='+str(result),'to='+str(report))
    call('stats','from='+str(src),'to=original.pvl')
    def read(f):
        return re.findall(r'^\s*(?:Minimum|Maximum|Average|ValidPixels)\s*=\s*([-0-9.Ee+]+)',f.read_text(encoding='utf8',errors='replace'),re.M)
    values=read(report)
    require(len(values)>=3 and values==read(Path('original.pvl')),'Unicode IO did not preserve the measurements')
    # The HRSC support file invokes a second ISIS program. Its input includes
    # spaces and Chinese characters, as does its tabledump scratch directory.
    import zipfile
    under=folder.resolve()
    source=under/'火星 HRSC.cub'
    output=under/'扫描 参数.txt'
    with zipfile.ZipFile(root/'validation/cpp-data.zip')as archive:
        source.write_bytes(archive.read('data/socet/h2254_0000_s12-cropped.cub'))
    stage=under/'临时 表格'
    stage.mkdir()
    os.environ.update(TEMP=str(stage),TMP=str(stage),TMPDIR=str(stage),TEMPORARY=stage.as_posix())
    call('socetlinescankeywords','from='+source.as_posix(),'to='+output.as_posix())
    # From the upstream FunctionalTestSocetlinescankeywordsHRSC test.
    lines=output.read_text(encoding='utf8',errors='replace').splitlines()
    controls={'GROUND_ZERO':[-1.23270191076522,0.866560982464329,0],
              'DT_EPHEM':[0.02275584962632889],'T0_EPHEM':[182681232.72588417],
              'NUMBER_OF_EPHEM':[65],'NUMBER_OF_QUATERNIONS':[19199],
              'IKCODE':[-41219],'STARTING_EPHEMERIS_TIME':[182681232.9471848]}
    fields={}
    for line in lines:
        parts=line.split()
        if not parts or parts[0] not in controls:continue
        key=parts[0]
        actual=list(map(float,parts[1:]))
        expected=controls[key]
        require(key not in fields and len(actual)==len(expected) and
                all(abs(x-y)<=0.0001 for x,y in zip(actual,expected)),'HRSC support parameter differs '+key)
        fields[key]=actual
    require(controls.keys()==fields.keys(),'Incomplete HRSC support file')
    return {'reported':values,'hrsc':fields}
def largefile():
    # One last BSQ row beyond the signed 32-bit boundary. No large file is
    # delivered on the USB stick. Only the runner's temporary file is affected.
    import shutil
    head=b"""Object = IsisCube
  Object = Core
    StartByte = 65537
    Format = BandSequential
    Group = Dimensions
      Samples = 8192
      Lines = 65537
      Bands = 1
    End_Group
    Group = Pixels
      Type = Real
      ByteOrder = Lsb
      Base = 0.0
      Multiplier = 1.0
    End_Group
  End_Object
End_Object
Object = Label
  Bytes = 65536
End_Object
End
"""
    p=Path('large.cub')
    offset=65536+8192*65536*4
    sparse=False
    with p.open('wb') as f:
        if os.name=='nt':
            import msvcrt
            handle=ctypes.c_void_p(msvcrt.get_osfhandle(f.fileno()))
            returned=ctypes.c_uint32()
            sparse=bool(ctypes.windll.kernel32.DeviceIoControl(handle,0x900C4,None,0,None,0,ctypes.byref(returned),None))
            if not sparse:require(shutil.disk_usage('.').free>3*2**30,'NTFS sparse files unavailable and less than 3 GiB free')
        f.write(head)
        f.seek(offset)
        f.write(struct.pack('<8f',1,2,3,4,5,6,7,8))
        f.truncate(offset+8192*4)
    call('crop','from=large.cub','to=tail.cub','sample=1','line=65537','nsamples=8','nlines=1')
    call('stats','from=tail.cub','to=lastrow.pvl')
    values=Path('lastrow.pvl').read_text(encoding='utf8',errors='replace')
    require(re.search(r'Average\s*=\s*4\.50*\b',values),'Last row read incorrectly '+values[:380])
    return {'offset':offset,'bytes':p.stat().st_size,'sparse':sparse,'average':4.5}
def auxiliary():
    sys.path.insert(0,str(root/'tests'))
    import auxiliary as scripts
    func={'mockup':scripts.mockup,'segments':scripts.segments}[sys.argv[1]]
    return func(root,data,samples,call,require)
def external_index():
    sys.path.insert(0,str(root/'tests'))
    import external
    if sys.argv[1]=='reopen':return external.reopen(data,require)
    return external.test(root,data,call,require)
def exportguard():
    import xml.etree.ElementTree as ET
    call('lronac2isis','from='+str(samples/'upstream/lronac/nacl.img'),'to=original.cub')
    f=Path('original.cub')
    before=hashlib.sha256(f.read_bytes()).hexdigest()
    proc=subprocess.run([str(bin/'isisexport.exe'),'from=original.cub','to=original.xml'],
         stdin=subprocess.DEVNULL,stdout=subprocess.PIPE,stderr=subprocess.STDOUT,timeout=120)
    require(proc.returncode!=0 and b'must have different file names' in proc.stdout,
            'Expected collision rejected before writing, got '+str(proc.stdout[-450:]))
    require(hashlib.sha256(f.read_bytes()).hexdigest()==before and not Path('original.xml').exists(),'Input overwritten')
    for name in ('original.cub','guard.xml','guard.cub'):
        proc=subprocess.run([str(bin/'isisexport.exe'),'from=original.cub','to=guard.xml','data='+name],
             stdin=subprocess.DEVNULL,stdout=subprocess.PIPE,stderr=subprocess.STDOUT,timeout=120)
        require(proc.returncode==2 and b'must have different file names' in proc.stdout,
                'Expected DATA collision rejected before writing, got '+str(proc.stdout[-450:]))
        require(hashlib.sha256(f.read_bytes()).hexdigest()==before and not Path('guard.xml').exists() and
                not Path('guard.cub').exists(),'DATA overwrote another file')
    call('isisexport','from=original.cub','to=product.xml','data=导出 元数据.json')
    contents=json.loads(Path('导出 元数据.json').read_bytes())
    require('IsisCube' in contents['MainLabel'],'Missing ISIS JSON metadata')
    label=ET.parse('product.xml')
    product=Path('product.cub')
    def field(name):return label.findtext('.//{*}'+name)
    require(field('file_name')==product.name and int(field('file_size'))==product.stat().st_size,'Wrong exported cube or size')
    require(field('md5_checksum').lower()==hashlib.md5(product.read_bytes()).hexdigest(),'Exported data checksum')
    with product.open('rb') as s:start=int(re.search(br'StartByte\s*=\s*(\d+)',s.read(4096))[1])
    offset=int(label.findtext('.//{*}Array_2D_Image/{*}offset'))
    require(start-1==offset==int(field('object_length')),'Label does not address output BSQ cube')
    from osgeo import gdal
    import numpy as np
    src,dst=[gdal.Open(str(p)).ReadAsArray() for p in [f,product]]
    require(np.array_equal(src,dst),'Lossy BSQ export')
    sys.path.insert(0,str(root/'tests'))
    from cassis_bsq import exercise,filename
    actual=exercise(Path.cwd(),samples,root/'appdata/export'/filename,call)
    expected=json.loads((root/'tests/cassis-reference.json').read_bytes())['observations']
    require(actual==expected,'CaSSIS BSQ XML or image mismatch '+str(actual))
    # Separate directories prevent a failed automatic export from reading
    # back either of the previously checked, explicitly templated products.
    auto=Path.cwd()/'automatic'
    auto.mkdir()
    before=Path.cwd()
    try:
        os.chdir(auto)
        routed=exercise(auto,samples,None,call)
    finally:os.chdir(before)
    require(routed==expected,'Automatically selected CaSSIS label or pixels differ '+str(routed))
    explicit=before/'explicit'
    explicit.mkdir()
    try:
        os.chdir(explicit)
        named=exercise(explicit,samples,root/'appdata/export/TGOCaSSIS.tpl',call)
        require(named==expected,'Explicit CaSSIS export label or pixels differ')
        # A user template with the same basename must still be honored.
        custom=explicit/'TGOCaSSIS.tpl'
        custom.write_text('<user_template>untouched</user_template>',encoding='ascii')
        call('isisexport','from=frame.cub','to=custom.xml','template='+custom.as_posix())
        require((explicit/'custom.xml').read_text(encoding='utf-8-sig').strip()==custom.read_text(),
                'Explicit user template was replaced')
    finally:os.chdir(before)
    return {'preserved':True,'data_aliases':3,'metadata':True,'pixels':int(dst.size),'bytes':product.stat().st_size,'offset':offset,'cassis_bsq':actual,'cassis_auto':routed,'cassis_named':named,'custom_template':True}
def download():
    # Local alias verifies rclone's actual transfer and filters without network access.
    src=data/'base/kernels/lsk'
    cfg=Path('local.conf')
    cfg.write_text('[demo]\ntype = alias\nremote = '+src.as_posix()+'\n',encoding='utf8')
    call('python','-I','-B','-X','utf8',str(bin/'downloadIsisData.py'),'demo','out','--config',str(cfg),'--include','naif0012.tls')
    path=Path('out/demo/naif0012.tls')
    require(path.read_bytes()==(src/path.name).read_bytes() and len(list(path.parent.iterdir()))==1,'Filtered transfer failed')
    official=call('rclone','listremotes','--config='+str(root/'etc/isis/rclone.conf'))
    require('mro:' in official and 'lro:' in official and 'base:' in official,'Mission config is missing')
    sys.path.insert(0,str(root/'tests'))
    from download_trials import run as filter_tests
    trials=filter_tests(root,Path.cwd()/'local-selection')
    return {'verified':path.name,'remotes':len(official.splitlines()),'filters':trials}
def image_exercise():
    sys.path.insert(0,str(root/'tests'))
    from image_exercises import compare,run
    task=sys.argv[1]
    reference=json.loads((root/'tests/plan.json').read_bytes())['image_exercises']['results'][task]
    observed=run(root,Path.cwd()/'image',task,os.environ.copy())
    return dict(observed=observed,comparison=compare(task,reference,observed))

if __name__=='__main__':
    funcs={'supervisor':supervisor_check,'angles':angles,'plugins':plugins,'bindings':bindings,'SpiceQL':lambda:spiceql(False),'web':lambda:spiceql(True),
           'jpeg':image_exercise,'equalizer':image_exercise,'filesystem':fscheck,'unicode':unicode,'large-file':largefile,'export-guard':exportguard,'download':download,'external-index':external_index,'mockup':auxiliary,'segments':auxiliary,'reopen':external_index}
    val=funcs[sys.argv[1]]()
    print('ISIS_COMPONENT='+json.dumps(val,ensure_ascii=True),flush=True)
