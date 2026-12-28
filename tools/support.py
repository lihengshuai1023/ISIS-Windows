"""Build Unicode entry point, resource manifest and native diagnostics."""
from layout import *
from stage import update
os.chdir(w)
opts=f'-I{ucrt}/include/qt6 -I{ucrt}/include/qt6/QtCore -I{ucrt}/include/qt6/QtGui -I{ucrt}/include/qt6/QtWidgets -DQT_NO_DEBUG'
update(build/'gen/native.rc',f'1 24 "{a}/src/native.manifest"\n')
n=[f'''builddir = build/log/support
rule obj
  command = {cpp} {opts} -c $in -o $out
  description = WIN $in
rule res
  command = {tool}/x86_64-w64-mingw32-windres --preprocessor={tool}/clang-21 --preprocessor-arg=-E --preprocessor-arg=-xc --preprocessor-arg=-DRC_INVOKED -O coff -i $in -o $out
  description = MANIFEST $in
build build/support/manifest.o: res build/gen/native.rc | {a}/src/native.manifest
''']
for name in ('win_main','window_probe','windows_support'):
    n.append(f'build build/support/{name}.o: obj {a}/src/{name}.cpp')
update(build/'support.ninja','\n'.join(n)+'\n')
