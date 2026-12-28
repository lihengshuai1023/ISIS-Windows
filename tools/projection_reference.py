"""Build a separate Linux plugin to test the projected model with defined heights."""
from layout import *
from stage import update
import subprocess,concurrent.futures
root=build/'reference-tools/projection'
folder=root/'lib/csmplugins'
folder.mkdir(parents=True,exist_ok=True)
compiler=linux/'bin/x86_64-conda-linux-gnu-g++'
sources=sorted((dep/'usgscsm/src').glob('*.cpp'))
incs=[dep/'usgscsm/include/usgscsm',linux/'include',linux/'include/csm',linux/'include/eigen3']
def obj(p):
    alt=build/'mission/USGSCSM'/p.name
    if alt.is_file():p=alt
    file=root/(p.stem+'.o')
    if not file.exists() or file.stat().st_mtime_ns < p.stat().st_mtime_ns:
        subprocess.run([compiler,'-std=c++17','-O1','-DNDEBUG','-fPIC','-ffp-contract=off','-c',p,
            *['-I'+str(i) for i in incs],'-o',file],cwd=w,check=True)
        print('Linux projection control',p.name,flush=True)
    return file
with concurrent.futures.ThreadPoolExecutor(2) as pool:objs=list(pool.map(obj,sources))
subprocess.run([compiler,'-shared',*objs,'-L'+str(linux/'lib'),'-Wl,-rpath,'+str(linux/'lib'),
    '-lale','-lcsmapi','-lproj','-Wl,-z,defs','-o',folder/'libusgscsm.so'],check=True,cwd=w)
for path in ('bin','appdata','3rdParty','lib/Camera.plugin','lib/Projection.plugin','IsisPreferences','TestPreferences','isis_version.txt','ale_version.txt'):
    new=root/path
    if not new.exists() and not new.is_symlink() and (linux/path).exists():new.symlink_to(linux/path)
print('Isolated reference tree ready',root,flush=True)
