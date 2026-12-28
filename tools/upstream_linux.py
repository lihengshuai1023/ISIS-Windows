"""Build the same test sources against the installed Linux ISIS libraries for comparison."""
from layout import *
from stage import update
import re
root=build/'gtest'
dest=root/'host'
dest.mkdir(exist_ok=True)
includes=['','isis','qt6','eigen3','tnt','SpiceQL','cspice','geos','csm','opencv4','bullet',
          *['qt6/Qt'+x for x in 'Gui Concurrent Core Xml Widgets Core5Compat Network Sql Test OpenGL PrintSupport'.split()]]
missions=re.search(r'set\(MISSION_LIBS(.*?)\)',(src/'tests/CMakeLists.txt').read_text(),re.S)[1].split()
libs=['gmock','gtest','isis','core','sensorutilities',*missions,'csmapi','Qt6Concurrent','Qt6Widgets','Qt6Gui','Qt6Core','Qt6Network',
      'Qt6Xml','xerces-c','Qt6Core5Compat','Qt6Test','gsl','geos','SpiceQL','cspice','ale','opencv_core','gdal',
      'hdf5','armadillo','cholmod','Qt6PrintSupport','Qt6Sql','geos_c','proj','opencv_imgproc','opencv_imgcodecs',
      'opencv_xfeatures2d','opencv_calib3d','opencv_features2d','embree3','tiff','protobuf','boost_filesystem','boost_thread','BulletDynamics-float64','BulletCollision-float64','LinearMath-float64','z','pthread']
cc=linux/'bin/x86_64-conda-linux-gnu-g++'
flags='-std=c++20 -O0 -g0 -fPIC -w -DISIS_LITTLE_ENDIAN=1 -DNDEBUG -DUSE_UNSTABLE_GEOS_CPP_API -D_SOURCE_PREFIX=\\".\\" -DBT_USE_DOUBLE_PRECISION '
flags+=' '.join('-I'+str(linux/'include'/i) for i in includes)
header=dest/'precomp.h'
update(header,'''#include <gtest/gtest.h>
#include <gmock/gmock.h>
#include <QString>
#include <QFile>
#include <QDir>
#include <QDateTime>
#include <QTextStream>
#include <QApplication>
#include <nlohmann/json.hpp>
#include <Eigen/Core>
''')
lines=[f'''builddir = build/log/googletest-linux
rule head
  command = {cc} {flags} -x c++-header $in -o $out
  description = PCH
rule host
  command = {cc} {flags} -MMD -MF $out.d -include {header} -c $in -o $out
  depfile = $out.d
  description = LINUX $in
rule sensor
  command = {cc} {flags} -I{linux}/include/sensorutilities -I{linux}/include/ale -MMD -MF $out.d -include {header} -c $in -o $out
  depfile = $out.d
  description = SENSOR $in
rule testing
  command = {cc} -L{linux}/lib -Wl,-rpath,{linux}/lib $in {' '.join('-l'+k for k in libs)} -o $out
  description = LINUX LINK
build build/gtest/host/precomp.h.gch: head build/gtest/host/precomp.h''']
names=[]
for path in sorted((root/'src').rglob('*.cpp')):
    target='build/gtest/host/'+path.relative_to(root/'src').with_suffix('.o').as_posix()
    rule='sensor' if path.name=='SensorUtilWrappersTests.cpp' or path.parent.name=='sensor' else 'host'
    lines.append(f'build {target}: {rule} {path.relative_to(w)} | build/gtest/host/precomp.h.gch')
    names.append(target)
if len(names)!=244:raise ValueError('Run upstream_cpp.py first')
lines.append('build build/gtest/host/full/isis-tests: testing '+' '.join(names))
update(build/'gtest-linux.ninja','\n'.join(lines)+'\n')
