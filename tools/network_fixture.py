from layout import *
from data import env
import subprocess,sys,shutil,gzip,tempfile
target=w/'build/network_fixture'
include=linux/'include'
compiler=linux/'bin/x86_64-conda-linux-gnu-g++'
cmd=[str(compiler),'-std=c++20','-O0','-fPIC','-I'+str(include/'isis'),'-I'+str(include)]
for p in ('qt6','qt6/QtCore','qt6/QtGui','qt6/QtWidgets','qt6/QtXml','qt6/QtNetwork','qt6/QtCore5Compat','eigen3','geos','cspice','csm','opencv4'):
    cmd.append('-I'+str(include/p))
cmd.extend([str(a/'src/network_fixture.cpp'),'-L'+str(linux/'lib'),'-Wl,-rpath,'+str(linux/'lib'),'-lisis','-lcore','-lQt6Core','-lQt6Gui','-o',str(target)])
subprocess.run(cmd,cwd=w,check=True)
if '--clipper' in sys.argv:
    subprocess.run([target,out/'samples/upstream/eis2isis',out/'samples/network','clipper'],cwd=w/'lintest',env=env(),check=True)
elif '--lidar' in sys.argv or '--special' in sys.argv:
    folder,kind=('defaultImage','special') if '--special' in sys.argv else ('lidarObservationPair','lidar')
    with tempfile.TemporaryDirectory(dir=w) as work:
        subprocess.run([target,out/'samples/upstream'/folder,work,kind],cwd=w/'lintest',env=env(),check=True)
        dest=out/'samples/network'
        dest.mkdir(exist_ok=True,parents=True)
        for cube in Path(work).glob('*.cub'):
            if cube.name=='crater.cub':
                shutil.copyfile(cube,dest/cube.name)
                continue
            with cube.open('rb') as reader, gzip.GzipFile(dest/(cube.name+'.gz'),'wb',compresslevel=3,mtime=0) as writer:
                shutil.copyfileobj(reader,writer,1024**2)
            print(cube.name,cube.stat().st_size)
else:
    subprocess.run([target,out/'samples/upstream/threeImageNetwork',out/'samples/network'],cwd=w/'lintest',env=env(),check=True)
