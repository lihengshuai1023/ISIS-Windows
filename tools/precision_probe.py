"""Rebuild the same camera diagnostic for native Windows and reference Linux."""
from layout import *
import argparse,hashlib,math,shutil,subprocess,tempfile,zipfile
from camera_roundoff import POINTS,source,sha

def compile_probes(dest,family='precision'):
    if family not in ('precision','diagnostic'):raise ValueError('Unknown scientific probe')
    sourcefile=a/'src'/(family+'_probe.cpp')
    opts=shlex.split((build/'opts.txt').read_text())
    subprocess.run([*shlex.split(cpp),*opts,sourcefile,'-fuse-ld=lld','-Wl,--no-insert-timestamp',
                    '-Wl,--stack,33554432','build/libisis.dll.a','build/libcspice.dll.a',
                    '-lQt6Core','-lQt6Gui','-lQt6Widgets','-lQt6Sql','-o',dest/(family+'-probe.exe')],
                   cwd=w,check=True)
    inc=linux/'include'
    dirs=['','isis','qt6','qt6/QtCore','qt6/QtSql','qt6/QtConcurrent','qt6/QtGui','qt6/QtWidgets',
          'qt6/QtXml','qt6/QtNetwork','qt6/QtCore5Compat','eigen3','geos','cspice','csm','opencv4','tnt','SpiceQL']
    subprocess.run([linux/'bin/x86_64-conda-linux-gnu-g++','-std=c++20','-O1','-fPIC',
                    '-DISIS_LITTLE_ENDIAN=1','-DUSE_UNSTABLE_GEOS_CPP_API',
                    *['-I'+str(inc/d)for d in dirs],sourcefile,'-L'+str(linux/'lib'),
                    '-Wl,-rpath,'+str(linux/'lib'),'-lisis','-lcore','-lQt6Core','-lQt6Gui',
                    '-lQt6Widgets','-lQt6Sql','-lcspice','-o',dest/(family+'-probe')],cwd=w,check=True)

def reference(kit,dest):
    from data import env
    result=dict(source=sha(a/'src/precision_probe.cpp'),host=sha(dest/'precision-probe'),
                native=sha(dest/'precision-probe.exe'),library=sha(linux/'lib/libisis.so'),cameras={})
    with tempfile.TemporaryDirectory(prefix='optics-',dir=w/'scratch')as tmp:
        for cam,points in POINTS.items():
            folder=Path(tmp)/cam
            folder.mkdir()
            item,digest,original=source(kit,cam)
            sample=folder/'frame.cub'
            if original:shutil.copyfile(original,sample)
            else:
                with zipfile.ZipFile(kit/'validation/cpp-data.zip')as z,z.open(item)as i,sample.open('xb')as o:
                    shutil.copyfileobj(i,o)
            if sha(sample)!=digest:raise ValueError('Camera data mismatch')
            (folder/'measure.txt').write_text(''.join(f'{x} {y}\n'for x,y in points))
            data=(kit/'data').as_posix()
            ctx=dict(env(),ISISDATA=data,SPICEROOT=data,ALESPICEROOT=data,HOME=str(folder),
                     TEMPORARY=str(folder),SPICEQL_CACHE_DIR=str(folder/'cache'))
            ctx.pop('LD_PRELOAD',None)
            (folder/'cache').mkdir()
            shutil.copyfile(kit/'etc/SpiceQL/spiceqldb.hdf',folder/'cache/spiceqldb.hdf')
            subprocess.run([dest/'precision-probe','camera'],cwd=folder,env=ctx,timeout=150,check=True)
            rows=[list(map(float,s.split()))for s in (folder/'measure.out').read_text().splitlines()]
            if ([tuple(r[:2])for r in rows]!=points or
                    any(len(r)!=6 or not all(map(math.isfinite,r)) for r in rows)):
                raise ValueError('Wrong probe output')
            result['cameras'][cam]=dict(sha256=digest,rows=rows)
    (dest/'optics.json').write_text(json.dumps(result,allow_nan=False,indent=1)+'\n')

if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('kit',type=Path)
    p.add_argument('output',type=Path)
    args=p.parse_args()
    args.output.mkdir(parents=True,exist_ok=True)
    compile_probes(args.output.resolve())
    reference(args.kit.resolve(),args.output.resolve())
