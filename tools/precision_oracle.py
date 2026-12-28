"""Run in the isolated ISIS port build directory. Linux control only."""
from pathlib import Path
import sys,os,subprocess,json
from layout import *
import warp
folder=build/'prec123'
dest=folder/'bilinear'
dest.mkdir(exist_ok=True,parents=True)
if not (folder/'dem').exists(): (folder/'dem').symlink_to(build/'reference-tools/dem',target_is_directory=True)
source=(src/'src/base/objs/ProcessRubberSheet/ProcessRubberSheet.cpp').read_text()
code=warp.adapt(source,True)
qs=source[source.index('  void ProcessRubberSheet::QuadTree('):]
qs=qs[:qs.index('\n  /**')]
anchor='iportal.DoubleBuffer());'
assert qs.count(anchor)==1
qs=qs.replace(anchor,anchor+'''
          if (std::isfinite(otile[i]) && std::abs(otile[i])<1.e6) {
            const double z=(otile[i]-OutputCubes[0]->base())/OutputCubes[0]->multiplier();
            if (std::abs(z-std::floor(z)-0.5)<0.002) {
              static std::ofstream output("trace-"+QFileInfo(OutputCubes[0]->fileName()).fileName().toStdString()+".raw",std::ios::binary);
              const double v[]={double(otile.Sample(i)),double(otile.Line(i)),inputSamp,inputLine,otile[i],z};
              output.write(reinterpret_cast<const char*>(v),sizeof(v));
            }
          }''')
out='#include <QFileInfo>\n#include <fstream>\n'+code[:code.rindex('}')]+qs+'\n}\n'
file=dest/'oracle.cpp'
file.write_text(out)
includes=('','isis','qt6','qt6/QtGui','qt6/QtConcurrent','qt6/QtCore','qt6/QtXml','qt6/QtWidgets','qt6/QtCore5Compat','qt6/QtNetwork','eigen3','tnt','SpiceQL','cspice','geos','csm','opencv4')
cmd=[linux/'bin/x86_64-conda-linux-gnu-g++','-std=c++20','-O2','-fPIC','-shared','-DISIS_LITTLE_ENDIAN=1','-DUSE_UNSTABLE_GEOS_CPP_API',*['-I'+str(linux/'include'/x) for x in includes],file,'-L'+str(linux/'lib'),'-Wl,-rpath,'+str(linux/'lib'),'-lisis','-lcore','-lQt6Core','-lQt6Gui','-o',dest/'libreferencewarp.so']
subprocess.run(cmd,check=True)
print('ready')
