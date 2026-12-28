"""Build the amended commands isolated from the stock Linux environment."""
from layout import *
from stage import update
import appfix,aml_fixes,subprocess,sys
tools=build/'reference-tools'
optional='--optional' in sys.argv
if optional:tools=tools/'argtypes'
tools.mkdir(exist_ok=True,parents=True)
inc=linux/'include'
for app in (('jitterfit','lronacpho','isisexport','appjit','spicefit') if optional else ('camstats','caminfo','shadow','mdiscal','phoemplocal','barscale','nocam2map','eisstitch','tgocassisunstitch','isisexport','apollofindrx','csminit','findimageoverlaps')):
    if any(not x.startswith('--') for x in sys.argv[1:]) and app not in sys.argv:continue
    path=src/'src'/('messenger' if app=='mdiscal' else 'apollo' if app=='apollofindrx' else 'lro' if app=='lronacpho' else 'clipper' if app in ('eisstitch','jitterfit') else 'tgo' if app=='tgocassisunstitch' else 'base')/'apps'/app/'main.cpp'
    source=tools/(app+'.cpp')
    body=appfix.apply(str(path),path.read_text())
    if app=='phoemplocal' and '--diagnostic' in sys.argv:
        # Isolated grid dump for independent two-column least squares.
        tools=tools/'grid'
        tools.mkdir(exist_ok=True,parents=True)
        source=tools/'phoemplocal.cpp'
        body=body.replace('#include "Isis.h"','#include "Isis.h"\n#include <iomanip>').replace('  double xa = 0.0;', '''  ofstream probe("geometry.tsv");
  probe << std::setprecision(17);
  for (int j=0; j<NL; ++j) for (int i=0; i<NS; ++i) {
    probe << hapkeVal.m_incImg[i][j] << " " << hapkeVal.m_emaImg[i][j]
          << " " << hapkeVal.m_hapkeImg[i][j] << endl;
  }
  probe.close();
  double xa = 0.0;''')
    if optional:body=aml_fixes.apply(str(path),body)
    update(source,body)
    extra=[]
    if app in ('jitterfit','lronacpho','camstats','caminfo','shadow','eisstitch','tgocassisunstitch','isisexport','apollofindrx','csminit','findimageoverlaps'):
        p=path.parent/(app+'.cpp')
        extra=[tools/(app+'_impl.cpp')]
        impl=appfix.apply(str(p),p.read_text())
        if optional:impl=aml_fixes.apply(str(p),impl)
        if app=='jitterfit':
            # Preserve Unicode output paths in the UTF-8 Linux comparison.
            assert impl.count('.toLatin1().data()')==4
            impl=impl.replace('.toLatin1().data()', '.toUtf8().constData()')
        update(extra[0],impl)
        if app=='lronacpho':extra.extend([path.parent/'LROCEmpirical.cpp','-llro'])
    if app in ('camstats','caminfo'):
        camera=src/'src/base/objs/CameraStatistics'
        for name in ('CameraStatistics.h','CameraStatistics.cpp'):
            inp=camera/name
            update(tools/name,appfix.apply(str(inp),inp.read_text()))
        extra.extend(['-DISIS_RADIUS_TWO_PASS',tools/'CameraStatistics.cpp'])
    if app=='shadow':
        # An independent oracle: read every ray portal through Cube::read,
        # even the ones fully contained in the brick. Windows keeps its fast
        # cache path only for fully covered portals. This checks the edges.
        p=path.parent/'ShadowFunctor.cpp'
        old='if (!portal.CopyOverlapFrom(*quickCache))'
        assert p.read_text().count(old)==1
        extra.append(tools/'ShadowFunctor.cpp')
        update(extra[-1],p.read_text().replace(old,''))
    if app=='findimageoverlaps':
        srcfile=src/'src/base/objs/ImageOverlapSet/ImageOverlapSet.cpp'
        extra.append(tools/'ImageOverlapSet.cpp')
        update(extra[-1],appfix.apply(str(srcfile),srcfile.read_text()))
    excludes=('','isis','qt6','qt6/QtGui','qt6/QtConcurrent','qt6/QtCore','qt6/QtXml','qt6/QtWidgets','qt6/QtCore5Compat','qt6/QtNetwork','eigen3','tnt','SpiceQL','cspice','geos','csm','opencv4')
    cmd=[linux/'bin/x86_64-conda-linux-gnu-g++','-std=c++20','-O0','-fPIC','-DISIS_LITTLE_ENDIAN=1','-DUSE_UNSTABLE_GEOS_CPP_API',
        '-I'+str(path.parent),*['-I'+str(inc/x) for x in excludes],source,*extra,'-L'+str(linux/'lib'),'-Wl,-rpath,'+str(linux/'lib'),
        '-lisis','-lcore','-lcsmapi','-lQt6Concurrent','-lQt6Widgets','-lQt6Gui','-lQt6Core','-lQt6Network','-lQt6Xml','-lxerces-c','-lQt6Core5Compat','-lgsl','-lgeos','-lSpiceQL','-lcspice','-o',tools/app]
    subprocess.run(cmd,check=True,cwd=w)
    print('Amended Linux front-end',app,flush=True)
