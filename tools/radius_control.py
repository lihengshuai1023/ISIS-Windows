"""Reproduce the default camstats statistic from both full streams of raw radii."""
from pathlib import Path
import argparse,sys,hashlib,os,subprocess,shutil,struct,math,json,re,zipfile
from statistics import stdev

def digest(path):
    with path.open('rb') as f:return hashlib.file_digest(f,'sha256').hexdigest()

APP='camstats'
KEY='CPP-FunctionalTestsCamstats'
NAME='CamStats.FunctionalTestCamstatsDefaultParameters'
FIXTURE='data/camstats/camstats-default.cub'
EXPECTED=54.219159576357001
TOL=3.9e-05
HERE=Path(__file__).resolve().parent
def instrument(body):
    anchor='      m_localRaduisStat->AddData(cam->LocalRadius().meters());'
    if body.count(anchor)!=1:raise ValueError('Radius source changed')
    block='''      const double radius = cam->LocalRadius().meters();
      m_localRaduisStat->AddData(radius);
      static std::ofstream raw("radii.raw",std::ios::binary);
      const int32_t xy[] = {sample,line};
      raw.write(reinterpret_cast<const char *>(xy),sizeof(xy));
      raw.write(reinterpret_cast<const char *>(&radius),sizeof(radius));
      if (!raw) throw std::runtime_error("Could not record local radii");'''
    return '#include <fstream>\n#include <cstdint>\n#include <stdexcept>\n'+body.replace(anchor,block)

def make(dest,win):
    from layout import a,build,w,src,linux,tool
    d=dest/('wine' if win else 'linux')
    d.mkdir(exist_ok=True,parents=True)
    directory=src/'src/base'
    origin=(build/'stage/isis/src/base' if win else directory)
    cpp=d/'CameraStatistics.cpp'
    cpp.write_text(instrument((origin/'objs/CameraStatistics/CameraStatistics.cpp').read_text()))
    shutil.copyfile(directory/'apps/camstats/camstats.xml',d/'camstats.xml')
    if win:
        compiler=(build/'isis.ninja').read_text().split('rule obj\n',1)[1].split('rule separate\n',1)[0]
        linker=(build/'link.ninja').read_text().split('rule app\n',1)[1].split('build install/bin/isis.dll',1)[0]
        link=next(x for x in (build/'link.ninja').read_text().splitlines() if x.startswith('build install/bin/camstats.exe:'))
        target=d.relative_to(w).as_posix()
        link=link.replace('install/bin/',target+'/').replace('build/libisis.dll.a',
             target+'/stats.o build/win64/base/camstats__camstats.o build/libisis.dll.a')
        (d/'trace.ninja').write_text('builddir = '+target+'/log\nrule obj\n'+compiler+'rule app\n'+linker+
            'build '+target+'/stats.o: obj '+target+'/CameraStatistics.cpp | build/win64/precomp.pch\n'+link+'\n')
        subprocess.run([tool/'ninja','-j1','-f',d/'trace.ninja'],check=True,cwd=w)
    else:
        inc=linux/'include'
        app=directory/'apps/camstats'
        dirs=[app,directory/'objs/CameraStatistics']+[inc/k for k in ('','isis','qt6','qt6/QtGui','qt6/QtConcurrent',
            'qt6/QtCore','qt6/QtXml','qt6/QtWidgets','qt6/QtCore5Compat','qt6/QtNetwork','eigen3','tnt','SpiceQL','cspice','geos','csm','opencv4')]
        subprocess.run([linux/'bin/x86_64-conda-linux-gnu-g++','-std=c++20','-O1','-fPIC','-DISIS_LITTLE_ENDIAN=1',
            '-DUSE_UNSTABLE_GEOS_CPP_API',*['-I'+str(x)for x in dirs],app/'main.cpp',app/'camstats.cpp',cpp,
            '-L'+str(linux/'lib'),'-Wl,-rpath,'+str(linux/'lib'),'-lisis','-lcore','-lcsmapi','-lQt6Concurrent','-lQt6Widgets',
            '-lQt6Gui','-lQt6Core','-lQt6Network','-lQt6Xml','-lxerces-c','-lQt6Core5Compat','-lgsl','-lgeos','-lSpiceQL','-lcspice',
            '-o',d/APP],check=True,cwd=w)
    return d

def analyze(data):
    points=list(struct.iter_unpack('<iid',data))
    if [(s,l) for s,l,v in points]!=[(s,l) for l in range(1,101) for s in range(1,101)]:
        raise ValueError('Expected exactly the 100 by 100 default grid')
    values=[r for s,l,r in points]
    if not all(3411000<r<3413000 and math.isfinite(r) for r in values):raise ValueError('Invalid radius')
    n=len(values)
    # Stock Statistics uses two binary64 sums. Replay each individual addition.
    total=squares=0.0
    for v in values:
        total+=v
        squares+=v*v
    cancelled=math.sqrt(max(0,n*squares-total*total)/(n*(n-1)))
    # statistics.stdev uses exact rational sums of all binary inputs. Also
    # check by two passes with a high-accuracy summation of centered values.
    exact=stdev(values)
    mean=math.fsum(values)/n
    centered=math.sqrt(math.fsum((r-mean)**2 for r in values)/(n-1))
    if abs(centered-exact)>1e-12:raise ValueError('Independent sample deviations differ')
    return dict(n=n,minimum=min(values),maximum=max(values),mean=mean,legacy=cancelled,exact=exact,
                centered=centered,sha256=hashlib.sha256(data).hexdigest())

def run(root,d):
    win=os.name=='nt'
    exe=APP+('.exe' if win else '')
    work=d/'measure'
    work.mkdir()
    if win:
        sys.path.insert(0,str(root/'tests'))
        import run_suite
        run_suite.ROOT=root
        run_suite.BIN=root/'bin'
        env=run_suite.environment(work,True)
        library=root/'bin/isis.dll'
    else:
        env=dict(os.environ,HOME=str(work),ISISDATA=str(root/'data'),USER='test',
                 TEMPORARY=str(work),SPICEQL_CACHE_DIR=str(work/'cache'),PWD=str(work))
        library=Path(env['ISISROOT'])/'lib/libisis.so'
    (work/'cache').mkdir()
    shutil.copyfile(root/'etc/SpiceQL/spiceqldb.hdf',work/'cache/spiceqldb.hdf')
    with zipfile.ZipFile(root/'validation/cpp-data.zip') as z:
        image=z.read(FIXTURE)
    if image!=(root/'samples/upstream/camstats/camstats-default.cub').read_bytes():raise ValueError('Fixture mismatch')
    info=dict(source=hashlib.sha256(image).hexdigest(),library=digest(library),
              probe=digest(d/exe),instrumented=digest(d/'CameraStatistics.cpp'),script=digest(Path(__file__)))
    for key,folder in [('shipped',Path(env['ISISROOT'])/'bin'),('traced',d)]:
        (work/'scene.cub').write_bytes(image)
        command=folder/exe
        info[key+'_exe']=digest(command)
        p=subprocess.run([str(command),'from=scene.cub'],cwd=work,env=env,stdout=subprocess.PIPE,stderr=subprocess.STDOUT,timeout=1500)
        (d/(key+'.log')).write_bytes(p.stdout)
        token=re.findall(rb'LocalRadiusStandardDeviation\s*=\s*([0-9.Ee+-]+)',p.stdout)
        if p.returncode or len(token)!=1:raise ValueError(str(p.stdout[-720:]))
        info[key]=float(token[0])
        print(key,info[key],flush=True)
    info['stream']=analyze((work/'radii.raw').read_bytes())
    print(info['stream'],flush=True)
    (d/'result.json').write_bytes(json.dumps(info,indent=1).encode())

if __name__=='__main__':
    p=argparse.ArgumentParser()
    p.add_argument('dest',type=Path)
    p.add_argument('task',choices=['build-linux','build-wine','measure'])
    p.add_argument('kit',nargs='?',type=Path)
    opt=p.parse_args()
    if opt.task.startswith('build-'):
        sys.path.insert(0,str(HERE))
        make(opt.dest.resolve(),opt.task=='build-wine')
    else:
        run(opt.kit.resolve(),opt.dest.resolve()/('wine' if os.name=='nt' else 'linux'))
