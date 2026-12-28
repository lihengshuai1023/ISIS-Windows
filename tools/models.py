"""Cross-check USGSCSM's native binary plugin API against the Linux plugin."""
from layout import *
from stage import update
import subprocess,math,sys
def compile_probes():
    plugin=linux/'lib/csmplugins'
    file=a/'src/model_probe.cpp'
    folder=build/'reference-tools'
    folder.mkdir(parents=True,exist_ok=True)
    dest=out/'validation'
    dest.mkdir(parents=True,exist_ok=True)
    subprocess.run([linux/'bin/x86_64-conda-linux-gnu-g++','-std=c++17','-I'+str(linux/'include'),
        file,'-L'+str(linux/'lib'),'-lcsmapi','-ldl','-Wl,-rpath,'+str(linux/'lib'),
        '-o',folder/'model_probe'],check=True,cwd=w)
    compile_windows()
def compile_windows():
    file=a/'src/model_probe.cpp'
    dest=out/'validation'
    dest.mkdir(parents=True,exist_ok=True)
    subprocess.run([*shlex.split(cpp),'-fuse-ld=lld','-Wl,--no-insert-timestamp','-Wl,-s',
        '-I'+str(dep),file,build/'libcsm.dll.a','-o',dest/'model_probe.exe'],check=True,cwd=w)
def reference():
    cases=[]
    inputs=dep/'usgscsm/tests/data'
    from pathlib import Path
    for f in sorted(inputs.glob('*.json')):
        try:q=json.loads(f.read_bytes())
        except ValueError:continue
        if not isinstance(q,dict) or 'image_lines' not in q:continue
        name=f.stem
        line=q['image_lines']/2
        if name in ('orbitalLineScan','flippedOrbitalLineScan'):line=8.5
        if name=='orbitalPushFrame':line=6.0
        kind='state' if name=='constVelocityProj' else 'geometry'
        if name=='marsLineScanProj':kind='origin'
        args=[q['name_model'],str(line),str(q['image_samples']/2),kind]
        env=os.environ.copy()
        env.update(LD_LIBRARY_PATH=f'{linux}/lib/csmplugins:{linux}/lib',PROJ_DATA=str(linux/'share/proj'),GDAL_DATA=str(linux/'share/gdal'))
        if kind=='origin':
            plugin=build/'reference-tools/projection/lib/csmplugins'
            assert (plugin/'libusgscsm.so').is_file()
            env['LD_LIBRARY_PATH']=f'{plugin}:{linux}/lib'
        cmd=[build/'reference-tools/model_probe',str(f),*args]
        r=subprocess.run(cmd,text=True,capture_output=True,cwd=w,env=env,timeout=90)
        print(name,r.returncode,r.stdout[:210].strip(),r.stderr[-114:].strip(),flush=True)
        if r.returncode:raise RuntimeError('Linux model probe failed: '+name)
        values={}
        for row in r.stdout.splitlines():
            label,*v=row.split()
            values[label]=v[0] if label=='model' else [float(s) for s in v]
        if kind=='origin':
            # The upstream projected implementation uses an uninitialised Z;
            # the central sinusoidal pixel at lon=lat=0 has an exact solution.
            assert q['geotransform']==[-8000,1000,0,8000,0,-1000] and line==q['image_samples']/2==8
            assert q['radii']['unit']=='km' and '+lon_0=0.0 ' in q['projection']
            a_m=q['radii']['semimajor']*1000
            for height,key in [(0,'ground'),(100,'ground100')]:
                print('Analytic projection',key,values[key],'expected',a_m+height,flush=True)
                assert math.dist(values[key],[a_m+height,0.0,0.0])<1e-7
        cases.append({'name':name,'args':args,'reference':values})
    update(build/'model-checks.json',json.dumps(cases,allow_nan=False,indent=1)+'\n')
if __name__=='__main__':
    if sys.argv[1:]==['--windows-only']:compile_windows()
    else:
        compile_probes()
        reference()
