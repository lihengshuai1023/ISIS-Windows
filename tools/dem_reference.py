"""Additional paired reference for the width of the CSPICE surfpt_c found argument.
Use the full independent Linux ISIS library apart from a single rebuilt translation unit.
"""
from layout import *
from stage import update
import appfix,subprocess,sys,hashlib

def library(folder,amended=True,opt='-O2',diagnostic=False):
    folder.mkdir(exist_ok=True,parents=True)
    source=src/'src/base/objs/DemShape/DemShape.cpp'
    body=source.read_text()
    if amended:body=appfix.apply(str(source),body)
    if diagnostic:
        point='return pointRadiusKm - surfaceRadiusKm.kilometers();'
        assert body.count(point)==1
        body='#include <fstream>\n'+body.replace(point,'''static std::ofstream fp("dem.trace", std::ios::binary);
    const double coords[]={observerPos[0],observerPos[1],observerPos[2],lookDirection[0],lookDirection[1],lookDirection[2],
        t,intersectionPoint[0],intersectionPoint[1],intersectionPoint[2],pointRadiusKm,latDD,lonDD,
        m_demProj->WorldX(),m_demProj->WorldY(),surfaceRadiusKm.kilometers()};
    fp.write(reinterpret_cast<const char*>(coords),sizeof(coords));
    '''+point)
    file=folder/'DemShape.cpp'
    update(file,body)
    includes=('','isis','qt6','qt6/QtGui','qt6/QtConcurrent','qt6/QtCore','qt6/QtXml',
              'qt6/QtWidgets','qt6/QtCore5Compat','qt6/QtNetwork','eigen3','tnt','SpiceQL','cspice','geos','csm','opencv4')
    lib=folder/'libdem.so'
    cmd=[linux/'bin/x86_64-conda-linux-gnu-g++','-std=c++20',opt,'-fPIC','-shared','-DISIS_LITTLE_ENDIAN=1',
         '-DUSE_UNSTABLE_GEOS_CPP_API',*['-I'+str(linux/'include'/x) for x in includes],file,'-L'+str(linux/'lib'),
         '-Wl,-rpath,'+str(linux/'lib'),'-lisis','-lcore','-lQt6Core','-lQt6Gui','-lQt6Widgets','-lcspice','-o',lib]
    subprocess.run(cmd,check=True)
    return lib

def mosaic_library():
    # Keep the ABI of the installed Linux library. Use a scoped thread-local
    # flag rather than adding a member to an installed class. Only the automatic
    # union of multiple non-ring frames gets the rounding guard.
    folder=build/'reference-tools'/'dem'
    folder.mkdir(exist_ok=True,parents=True)
    source=src/'src/base/objs/ProcessMapMosaic/ProcessMapMosaic.cpp'
    body=source.read_text()
    body='''#include <QScopedValueRollback>
#include <cmath>
namespace {
thread_local bool joiningImages = false;
int columnsNeeded(double distance) {
    const auto whole=std::nearbyint(distance);
    if (joiningImages && whole > 0 && std::abs(distance-whole)<=1e-9) return (int)whole;
    return (int)std::ceil(distance);
}
}
'''+body
    anchor='    return SetOutputCube(propagationCubes[0].toString(), xmin, xmax, ymin, ymax,'
    assert body.count(anchor)==2
    body=body.replace(anchor,'    QScopedValueRollback<bool> scope(joiningImages, propagationCubes.size()>1);\n'+anchor,1)
    for item in ('firstProj->ToWorldX(xmax) - firstProj->ToWorldX(xmin)',
                 'firstProj->ToWorldY(ymin) - firstProj->ToWorldY(ymax)'):
        anchor='(int)(ceil('+item+') + 0.5)'
        assert body.count(anchor)==2
        body=body.replace(anchor,'columnsNeeded('+item+')',1)
    file=folder/'ProcessMapMosaic.cpp'
    update(file,body)
    includes=('','isis','qt6','qt6/QtGui','qt6/QtConcurrent','qt6/QtCore','qt6/QtXml',
              'qt6/QtWidgets','qt6/QtCore5Compat','qt6/QtNetwork','eigen3','tnt','SpiceQL','cspice','geos','csm','opencv4')
    lib=folder/'libgrid.so'
    cmd=[linux/'bin/x86_64-conda-linux-gnu-g++','-std=c++20','-O2','-fPIC','-shared','-DISIS_LITTLE_ENDIAN=1',
         '-DUSE_UNSTABLE_GEOS_CPP_API',*['-I'+str(linux/'include'/x) for x in includes],file,'-L'+str(linux/'lib'),
         '-Wl,-rpath,'+str(linux/'lib'),'-lisis','-lcore','-lQt6Core','-lQt6Gui','-lQt6Widgets','-lcspice','-o',lib]
    subprocess.run(cmd,check=True)
    return lib

def pairs():
    groups={
        'official':['T-hijitter-withCrop'],
        'networks':['S-network-noproj','S-network-camtest','S-network-cam2cam','S-maps-map2cam'],
        'remaining':['R-thmproc-vis','R-hijitter-default'],
        'stability':['W-T-hijitter-withCrop','W-R-thmproc-vis','W-S-network-noproj']}
    rows=[]
    for group,tests in groups.items():
        index={x['id']:x for x in json.loads((build/(group+'_cases.json')).read_bytes())}
        for k in tests:
            c=index[k]
            c.pop('source',None)
            c.update(id='D-'+k,paired_with=k,dem_oracle=True,kind='dem-pair')
            if c['app']=='thmproc':c.update(id='D-grid-'+k,grid_oracle=True)
            rows.append(c)
    update(build/'dempairs_cases.json',json.dumps(rows,indent=1)+'\n')

if __name__=='__main__':
    if '--cases-only' not in sys.argv:
        mosaic_library()
        f=library(build/'reference-tools'/'dem') if '--grid-only' not in sys.argv else build/'reference-tools/dem/libdem.so'
        print('DemShape library',hashlib.sha256(f.read_bytes()).hexdigest(),flush=True)
    pairs()
