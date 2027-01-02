"""Default extended bilinear interpolation, tested against a separate Linux calculation."""
from layout import *
from stage import update
import subprocess,sys
def adapt(text,reference=False):
    begin=text.index('    // We have good corners ... create two equations')
    end=text.index('    // All done so remove the quad',begin)
    if reference:
        # Build just the affected method, with the exact original split,
        # miss and corner logic. The original Linux installation is untouched.
        start=text.index('  void ProcessRubberSheet::ProcessQuad(')
        return ('#include <cmath>\n#include <limits>\n'+text[:text.index('  /**')]+text[start:begin]
            +(a/'src/ReferenceWarp.inc').read_text()+text[end:text.index('  // Break input quad',end)]+'\n}\n')
    block=(a/'src/BilinearWarp.inc').read_text()
    start=text.index('  void ProcessRubberSheet::QuadTree(')
    trace=text[start:begin]
    point='    // Apply the map to the output tile'
    assert trace.count(point)==1 and trace.count('iportal.DoubleBuffer());')==1
    trace=trace.replace(point, (a/'src/WarpProbe.inc').read_text()+'\n'+point)
    trace=trace.replace('iportal.DoubleBuffer());','''iportal.DoubleBuffer());
          if (recordRounding && otile[i]>=VALID_MIN8) {
            const double code=(otile[i]-OutputCubes[0]->base())/OutputCubes[0]->multiplier();
            if (std::abs(code-std::floor(code)-0.5)<0.002) {
              const double v[]={double(otile.Sample(i)),double(otile.Line(i)),inputSamp,inputLine,otile[i],code};
              rounding.write(reinterpret_cast<const char*>(v),sizeof(v));
            }
          }''')
    return ('#include <cmath>\n#include <QFile>\n#include <QFileInfo>\n'+text[:start]+trace+
        '    static const auto warpMode = qgetenv("ISIS_STABLE_WARP");\n'
        '    // Unset or empty selects extended. "1" keeps the local double control.\n'
        '    // "0" and "legacy" use the original global determinant below.\n'
        '    if (warpMode.isEmpty() || warpMode == "extended" || warpMode == "1") {\n'
        '    const bool extended = warpMode != "1";\n'+block+
        '      delete quad;\n      quadTree.erase(quadTree.begin());\n      return;\n    }\n\n'+text[begin:])

def compile_oracle():
    folder=build/'reference-tools'/'bilinear'
    folder.mkdir(parents=True,exist_ok=True)
    original=src/'src/base/objs/ProcessRubberSheet/ProcessRubberSheet.cpp'
    file=folder/'reference.cpp'
    update(file,adapt(original.read_text(),True))
    includes=('','isis','qt6','qt6/QtGui','qt6/QtConcurrent','qt6/QtCore','qt6/QtXml',
              'qt6/QtWidgets','qt6/QtCore5Compat','qt6/QtNetwork','eigen3','tnt','SpiceQL','cspice','geos','csm','opencv4')
    cmd=[linux/'bin/x86_64-conda-linux-gnu-g++','-std=c++20','-O2','-fPIC','-shared','-DISIS_LITTLE_ENDIAN=1',
         '-DUSE_UNSTABLE_GEOS_CPP_API',*['-I'+str(linux/'include'/x) for x in includes],file,'-L'+str(linux/'lib'),
         '-Wl,-rpath,'+str(linux/'lib'),'-lisis','-lcore','-lQt6Core','-lQt6Gui','-o',folder/'libreferencewarp.so']
    subprocess.run(cmd,check=True,cwd=folder)
    print('Independent Linux area-weight reference ready',flush=True)

def cases():
    # These are additional paired trials. Do not substitute them for any
    # ordinary ISIS workflow, or count them as upstream invocations.
    selection={'networks':['S-network-skymap','S-network-noproj','S-network-cam2cam','S-maps-map2cam'],
        'extended':['S-CTX-cam2map','S-Apollo15-cam2map','S-ShadowCam-cam2map'],
        'official':['T-hijitter-withCrop','T-cam2map-boundary','T-cam2map-matchmap'],
        'remaining':['R-thmproc-vis'],
        'more':['S-ring-plane']}
    rows=[]
    for group,tests in selection.items():
        available={c['id']:c for c in json.loads((build/(group+'_cases.json')).read_bytes())}
        for key in tests:
            c=available[key]
            c.pop('source',None)
            c.update(id='W-'+key,kind='bilinear',stable_warp=True,paired_with=key)
            rows.append(c)
    rows.sort(key=lambda c:c['app']!='hijitter')
    update(build/'stability_cases.json',json.dumps(rows,indent=1)+'\n')
    print('Paired workflows',len(rows),flush=True)
if __name__=='__main__':
    if '--cases-only' not in sys.argv:compile_oracle()
    cases()
