"""PE/COFF linking. Export all public ISIS classes, required symbols and factory routines.
Use an explicit export list to leave room for Qt and STL template instantiations.
"""
from layout import *
from stage import update
import subprocess, re, sys, collections
os.chdir(w)
inventory=json.loads((build/'inventory.json').read_bytes())
apps=sorted(inventory['apps'])
objects=json.loads((build/'objects.json').read_bytes())
nm=tool/'x86_64-w64-mingw32-nm'
op4=dep/'opencv4/ucrt64/lib'
qt='Widgets OpenGLWidgets OpenGL Gui Core Core5Compat Xml Network PrintSupport Sql Concurrent Test Svg SvgWidgets Multimedia MultimediaWidgets Qml Quick WebChannel'.split()
libraries='''qwt-qt6 armadillo superlu openblas gfortran arpack gdal geotiff tiff geos_c geos proj xerces-c
gsl gslcblas cholmod amd spqr suitesparseconfig embree4 assimp BulletCollision BulletDynamics LinearMath
protobuf fmt spdlog curl hdf5 hdf5_cpp boost_filesystem-mt boost_thread-mt boost_date_time-mt boost_serialization-mt
boost_program_options-mt python3.14 openjp2 z sqlite3 yaml-cpp xml2'''.split()
opencv='core features2d xfeatures2d calib3d flann imgcodecs imgproc'.split()
win='winpthread ws2_32 shell32 advapi32 user32 gdi32 opengl32 ole32 oleaut32 uuid comdlg32 crypt32 bcrypt secur32 iphlpapi psapi'.split()
libs=([op4/f'libopencv_{mod}.dll.a' for mod in opencv]+
      [ucrt/'lib'/f'lib{mod}.dll.a' for mod in [*['Qt6'+q for q in qt],*libraries]]+
      sorted((ucrt/'lib').glob('libabsl_*.dll.a')))
for lib in libs:assert lib.is_file(),lib
winlibs=' '.join('-l'+s for s in win)
support='build/support/manifest.o build/support/win_main.o build/support/window_probe.o'
imports=['build/libcsm.dll.a','build/libcspice.dll.a','build/libisisangles.dll.a']
statics=['build/libnn.a','build/libspiceql.a','build/libale.a']
library_tail=' '.join(imports+list(map(str,libs)))+' '+winlibs
partial='--partial' in sys.argv

def scan(paths):
    for i in range(0,len(paths),48):
        data=subprocess.check_output([nm,'-A','-g',*paths[i:i+48]],text=True,errors='replace')
        for l in data.splitlines():
            if ':' not in l:continue
            path,rest=l.split(':',1)
            entry=rest.split(None,2)
            if len(entry)==2:typ,sym=entry
            elif len(entry)==3:addr,typ,sym=entry
            else:continue
            if sym.startswith(('.','?','__real@')):continue
            yield path,typ,sym

# Standalone decompressor objects contain process globals belonging only to that program.
local={'mocuncompress','vdcomp','apollowarp','warp','phohillier','lrowacpho'}
localobj=collections.defaultdict(list)
main={}
shared=[]
for obj,path in objects.items():
    if partial:obj=obj.replace('build/win64/','build/')
    if not Path(obj).exists():
        if not partial:raise FileNotFoundError(obj)
        continue
    if '/main/' in obj:
        main[Path(obj).stem]=obj
    elif '/apps/' in path and Path(path).parent.name in local:
        localobj[Path(path).parent.name].append(obj)
    else:shared.append(obj)
shared+=['build/support/windows_support.o','build/bind/Load.o']
external=list(main.values())+['build/bind/isiscore.o','build/bind/astroset.o']+[o for v in localobj.values() for o in v]
required=set()
for path,typ,sym in scan(external):
    if typ=='U':required.add(sym.removeprefix('__imp_'))
defined={}
origin=collections.defaultdict(list)
for path,typ,sym in scan(shared):
    if typ not in ('B','D','R','T','C'):continue
    defined[sym]=typ
    if sym in required or sym.startswith('_ZN4Isis'):origin[sym].append(path)
factories=set()
for file in (out/'lib').glob('*.plugin'):
    factories.update(re.findall(r'(?mi)^\s*Routine\s*=\s*(\w+)',file.read_text()))
missing=factories-set(defined)
if missing:
    print('Missing plugin routines',sorted(missing)[:12],len(missing),flush=True)
    if not partial:raise ValueError(missing)
exports={}
for sym,typ in defined.items():
    public=sym.startswith(('_ZN4Isis','_ZNK4Isis','_ZTVN4Isis','_ZTIN4Isis','_ZTSN4Isis','_ZN15SensorUtilities','_ZNK15SensorUtilities'))
    # Public free operators on ISIS values may be declared at global
    # scope (Angle's QDebug formatter is one example). Downstream clients
    # and the upstream C++ test suite need these exports as well.
    if sym.startswith(('_Zls','_Zrs','_Zeq','_Zne','_Zlt','_Zgt','_Zle','_Zge','_Zpl','_Zmi','_Zml','_Zdv')) and '4Isis' in sym:
        public=True
    # IsisAmlData.h defines its public parameter types at global scope.
    # Constructors and destructors are also called by external test clients.
    globals_api=('IsisAml','IsisAmlData','IsisChangeData','IsisGroupData','IsisParameterData',
                 'IsisHelperData','IsisListOptionData','md5wrapper')
    if any(sym.startswith((f'_ZN{len(k)}{k}',f'_ZNK{len(k)}{k}')) for k in globals_api):
        public=True
    if sym in factories or sym in required or (public and len(sym)<800):
        if any(ch in sym for ch in [' ', '@', '?', '=']):continue
        exports[sym]=' DATA' if typ in ('B','D','R','C') else ''
print('Shared objects',len(shared),'external',len(external),'symbols',len(defined),'exports',len(exports),'routines',len(factories),flush=True)
assert len(exports)<65535
update(build/'isis.def','LIBRARY isis.dll\nEXPORTS\n'+''.join('  '+sym+desc+'\n' for sym,desc in sorted(exports.items())))
update(build/'duplicates.json',json.dumps({k:v for k,v in origin.items() if len(v)>1},indent=1))
update(build/'libs.rsp',library_tail+'\n')
link=cpplink+' -Wl,--error-limit=0'
from angles import rotation_math
n=[f'''builddir = build/log/link
rule dll
  command = {link} {rotation_math} -shared @$out.rsp @build/libs.rsp -o $out -Wl,--out-implib,build/libisis.dll.a
  rspfile = $out.rsp
  rspfile_content = $in
  description = LIBRARY $out
rule app
  command = {link} -municode @$out.rsp @build/libs.rsp -o $out -Wl,--stack,33554432
  rspfile = $out.rsp
  rspfile_content = $in
  description = APP $out
build install/bin/isis.dll | build/libisis.dll.a: dll build/angles/rotation_math.o {' '.join(shared+statics)} build/isis.def | build/libs.rsp {' '.join(imports)}
''']
for name,obj in sorted(main.items()):
    appobjs=[obj,*localobj[name]]
    if name not in ('vdcomp','mocuncompress'):appobjs+=['build/libisis.dll.a',*statics]
    n.append(f'build install/bin/{name}.exe: app {support} {" ".join(appobjs)} | build/libs.rsp')
n.append('default install/bin/isis.dll '+' '.join(f'install/bin/{name}.exe' for name in sorted(main)))
update(build/'link.ninja','\n'.join(n)+'\n')
