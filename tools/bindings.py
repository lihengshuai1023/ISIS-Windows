"""Build native CPython modules from SpiceQL, ALE and the ISIS core interface."""
from layout import *
from stage import update
import subprocess,sys
os.chdir(w)
pyver='python3.14'
site=out/'lib'/pyver/'site-packages'
gen=build/'gen'
swig=linux/'bin/swig'
spinc=build/'mission/SpiceQL/include'
for mod,folder,interface,incl,flags in [
        ('pyspiceql',dep/'spiceql/bindings/python','pyspiceql.i',[spinc],['-DPY3','-keyword']),
        ('astroset',src/'python_bindings','astroset.i',[build/'inc',ucrt/'include/qt6/QtCore'],['-DPY3']),
        ('isiscore',src/'src/core/swig','isiscore.i',[build/'inc',ucrt/'include/qt6/QtCore'],[])]:
    dst=site/mod
    dst.mkdir(exist_ok=True,parents=True)
    init=folder/('python/__init__.py' if mod=='isiscore' else '__init__.py')
    update(dst/'__init__.py',init.read_bytes())
    wrapper=gen/(mod+'_wrap.cxx')
    import python_types
    entry=folder/interface
    if mod in ('isiscore','astroset'):entry=python_types.interface(mod,entry,gen)
    cmd=[swig,'-c++','-python',*flags,'-I'+str(folder),*['-I'+str(p) for p in incl],'-outdir',dst,'-o',wrapper,entry]
    import frozen
    sources=python_types.dependencies(mod,folder)
    if frozen.apply(wrapper,sources):
        frozen.apply(dst/(mod+'.py'),sources)
    elif not wrapper.is_file() or not (dst/(mod+'.py')).is_file() or '--force' in sys.argv or any(f.stat().st_mtime_ns>wrapper.stat().st_mtime_ns for f in sources):
        subprocess.run(cmd,check=True)
pyopts=f'-I{ucrt}/include/{pyver} -DPY_SSIZE_T_CLEAN -DPyString_FromString=PyUnicode_FromString -DPyInt_FromLong=PyLong_FromLong -DPyInt_AsLong=PyLong_AsLong'
opts=(build/'missionopts.txt').read_text().strip()
baseopts=(build/'opts.txt').read_text().strip()
from angles import rotation_math,rotation_private
n=[f'''builddir = build/log/bindings
rule bind
  command = {cpp} {pyopts} $flags -MMD -MF $out.d -c $in -o $out
  depfile = $out.d
  deps = gcc
  description = WRAP $in
rule so
  command = {cpplink} -shared $in $libs -o $out
  description = LINK $out
build build/bind/Load.o: bind {dep}/ale/src/Load.cpp
  flags = {opts}
build build/bind/pyspiceql.o: bind build/gen/pyspiceql_wrap.cxx
  flags = {opts}
build build/bind/astroset.o: bind build/gen/astroset_wrap.cxx
  flags = {baseopts}
build build/bind/isiscore.o: bind build/gen/isiscore_wrap.cxx
  flags = {baseopts}
build install/bin/libcspice.dll: so build/angles/rotation_math.o | build/libcspice.a build/libisisangles.dll.a
  libs = {rotation_math} {rotation_private} -Wl,--whole-archive build/libcspice.a -Wl,--no-whole-archive build/libisisangles.dll.a -Wl,--out-implib,build/libcspice.dll.a -Wl,--export-all-symbols
build install/lib/{pyver}/site-packages/pyspiceql/_pyspiceql.pyd: so build/bind/pyspiceql.o build/libspiceql.a | install/bin/libcspice.dll
  libs = build/libale.a build/libcspice.dll.a -lhdf5 -lhdf5_cpp -lpython3.14 -lcurl -lfmt -lspdlog -lws2_32 -lwinpthread
build install/lib/{pyver}/site-packages/astroset/_astroset.pyd: so build/bind/astroset.o build/libisis.dll.a
  libs = -lQt6Widgets -lQt6Gui -lQt6Core -lQt6Core5Compat -lpython3.14 -lwinpthread
build install/lib/{pyver}/site-packages/isiscore/_isiscore.pyd: so build/bind/isiscore.o build/libisis.dll.a
  libs = -lQt6Core -lQt6Core5Compat -lpython3.14
default build/bind/astroset.o build/bind/Load.o build/bind/isiscore.o install/lib/{pyver}/site-packages/pyspiceql/_pyspiceql.pyd install/bin/libcspice.dll''']
update(build/'bindings.ninja','\n'.join(n)+'\n')
