"""Rebuild the replaceable angle library. Only selected camera operations use this DLL."""
from layout import *
import subprocess,re

source=a/'third_party'/'angles'

def build_library():
    d=build/'angles'
    d.mkdir(exist_ok=True)
    def compile(*args):
        subprocess.run([cc,*shlex.split(basic),'-std=gnu17','-O2','-I'+str(source),
                        '-fuse-ld=lld',*args],cwd=d,check=True)
    objects=[]
    for tag,flags in (('base',[]),('fma',['-mfma','-ffp-contract=fast','-D__FP_FAST_FMA=1'])):
        for file in ('narrow','tan','atan','atan2'):
            obj=tag+'_'+file+'.o'
            objects.append(obj)
            names=['-Dplanet_'+v+'='+tag+'_'+v for v in ('sin','cos','atan','tan','atan2')]
            compile(*flags,*names,'-c',source/(file+'.c'),'-o',obj)
    compile('-shared',source/'angles.c',source/'table.c',*objects,
            '-Wl,--no-insert-timestamp','-Wl,--gc-sections','-Wl,-s',
            '-Wl,--out-implib,'+str(build/'libisisangles.dll.a'),'-o',out/'bin/isisangles.dll')
    print('Windows angle library built for baseline x86-64 and optional FMA',flush=True)

def adapt(name,text):
    symbols=()
    if name.endswith('SensorUtilities/src/MathUtils.cpp'):
        symbols=('sin','cos')
        begin=text.index('  Vec sphericalToRect')
        end=text.index('  GroundPt3D rectToSpherical',begin)
        body=text[begin:end]
        for f in symbols:
            assert body.count(f+'(') in (2,3)
            body=body.replace(f+'(', 'angle_'+f+'(')
        text=text[:begin]+body+text[end:]
    elif name.endswith(('/apollopanstitcher/apollopanstitcher.cpp','/apollopanstitcher/Trans2d3p.h')):
        # A one-ulp rotation error propagates through all seven chained
        # transforms before resampling. Match the Linux angles for both
        # the least-squares fit and the corresponding pixel transform.
        symbols=('cos','sin','atan2') if name.endswith('.cpp') else ('cos','sin')
        for f,count in zip(symbols,(21,21,3) if name.endswith('.cpp') else (1,1)):
            text,n=re.subn(r'\b'+f+r'\(', 'angle_'+f+'(',text)
            if n!=count:raise ValueError('Recheck Apollo angle operations')
    elif name.endswith('/MocWideAngleCamera/MocWideAngleDistortionMap.cpp'):
        symbols=('tan','atan')
        assert text.count('atan(')==text.count(' tan(')==2
        text=text.replace('atan(', 'angle_atan(').replace(' tan(', ' angle_tan(')
    elif name.endswith(('/SurfacePoint/SurfacePoint.cpp','/DemShape/DemShape.cpp')):
        symbols=('atan2',)
        assert text.count('atan2(')==2
        text=text.replace('atan2(', 'angle_atan2(')
    for f in symbols:
        args='double,double' if f=='atan2' else 'double'
        text='extern "C" __declspec(dllimport) double angle_'+f+'('+args+');\n'+text
    return text

def baseline_test():
    # Validate the exact same non-FMA objects even on a host supporting FMA.
    # Isolate the test DLL so it can never replace the normal dispatcher.
    from stage import update
    d=build/'angles-baseline'
    d.mkdir(exist_ok=True)
    code=(source/'angles.c').read_text()
    assert code.count('selected = supports_fma();')==1
    update(d/'angles.c',code.replace('selected = supports_fma();','selected = 0;'))
    base=build/'angles'
    objs=[base/('base_'+name+'.o') for name in ('narrow','tan','atan','atan2')]
    names=['-Dfma_'+v+'=base_'+v for v in ('sin','cos','tan','atan','atan2')]
    subprocess.run([cc,*shlex.split(basic),'-std=gnu17','-O2','-I'+str(source),*names,
        '-fuse-ld=lld','-shared',d/'angles.c',source/'table.c',*objs,'-Wl,--no-insert-timestamp',
        '-Wl,--gc-sections','-Wl,-s','-o',d/'isisangles.dll'],cwd=d,check=True)
    update(d/'check.py',"""import os,sys
from pathlib import Path
root=Path(__file__).resolve().parents[2]/'install'
os.environ.update(ISISROOT=str(root),ISISDATA=str(root/'data'),ISIS_SAMPLES=str(root/'samples'))
sys.path.insert(0,str(root/'tests'))
import components
components.bin=Path(__file__).resolve().parent
r=components.angles()
if r['fma']:raise RuntimeError('Unexpected FMA path')
print(components.json.dumps(r))
""")

if __name__=='__main__':
    import sys
    if '--baseline-test' in sys.argv:baseline_test()
    else:build_library()
