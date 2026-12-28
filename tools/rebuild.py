"""Rebuild all native programs, not the scientific test data. Run from Linux."""
from layout import *
from stage import update
import argparse,hashlib,subprocess,sys,shutil,datetime,time,collections

def generate_protocol(wine,force=False):
    gen=build/'gen'
    types=sorted((src/'src/control/objs/ControlNetVersioner').glob('*.proto'))
    if len(types)!=6:raise RuntimeError('Wrong ISIS control network source version')
    changed=[update(gen/q.name,q.read_bytes()) for q in types]
    expected=[gen/(p.stem+'.pb.'+kind) for p in types for kind in ('h','cc')]
    import frozen
    if not force and frozen.root is not None:
        for p in expected:frozen.apply(p,types)
    elif force or any(changed) or not all(p.is_file() for p in expected):
        env=os.environ.copy()
        for k in ('DISPLAY','WAYLAND_DISPLAY'):env.pop(k,None)
        env.setdefault('WINEDEBUG','-all')
        env.setdefault('WINEDLLOVERRIDES','mscoree,mshtml=')
        if 'WINEPREFIX' not in env:
            raise RuntimeError('Set WINEPREFIX to a separate existing test prefix for Windows protoc')
        subprocess.run([wine,ucrt/'bin/protoc.exe','--cpp_out=.',*[p.name for p in types]],
                       cwd=gen,env=env,check=True,timeout=300)
    for file in expected:
        if not file.exists() or b'Protobuf C++ Version: 7.36.2' not in file.read_bytes()[:500]:
            raise ValueError('Version mismatch '+str(file))
    print('Six protobuf interfaces for libprotobuf 7.36.2 are ready',flush=True)

def build_all(jobs):
    if not __debug__:raise RuntimeError('Do not run the build under python -O')
    if any(set(str(f)) & set(" \t\n$#'\"") for f in (w,a,src,vendor,host,linux)):
        raise ValueError('Use Linux build locations without shell metacharacters or spaces')
    if out!=w/'install':raise ValueError('Unset ISIS_PORT_INSTALL for compilation')
    os.chdir(w)
    def run(*argv):
        print(datetime.datetime.now().isoformat(timespec='seconds'),*argv,flush=True)
        subprocess.run(argv,cwd=w,check=True)
    def recipe(toolname,*args):run(sys.executable,'-B',a/'tools'/(toolname+'.py'),*args)
    def ninja(name,*targets):
        run(tool/'ninja','-f','build/'+name+'.ninja','-j',str(jobs),*targets)
    if not (vendor/'cspice/src/cspice/vrotv.c').exists():raise FileNotFoundError(vendor/'cspice')
    if not (ucrt/'bin/Qt6Core.dll').exists():raise FileNotFoundError('Run bootstrap.py to extract the Windows SDK')
    start=time.monotonic()
    recipe('stage')
    inventory=json.loads((build/'inventory.json').read_bytes())
    if len(inventory['apps'])!=367 or len(inventory['cpp'])!=1482:raise RuntimeError('Incomplete ISIS tree')
    for name in ('foundation','missions','support'):
        recipe(name)
        ninja(name)
    recipe('angles')
    recipe('compile')
    ninja('isis')
    recipe('bindings')
    ninja('bindings')
    recipe('link')
    ninja('link')
    ninja('bindings',*[f'install/lib/python3.14/site-packages/{x}/_{x}.pyd' for x in ('astroset','isiscore')])
    recipe('models','--windows-only')
    recipe('runtime','--prepare')
    recipe('materialize','--scripts')
    for app in inventory['apps']:
        if not (out/'bin'/(app+'.exe')).is_file():raise RuntimeError(app)
    print('Native build completed',len(inventory['apps']),'executables',round(time.monotonic()-start,2),'seconds',flush=True)

if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--jobs',type=int,default=4)
    parser.add_argument('--wine',type=Path,default=host/'lib/x86_64-linux-gnu/wine/wine')
    parser.add_argument('--proto-only',action='store_true')
    parser.add_argument('--regenerate',action='store_true')
    args=parser.parse_args()
    generate_protocol(args.wine,args.regenerate)
    if not args.proto_only:build_all(max(1,args.jobs))
