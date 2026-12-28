"""Build directory layout. The upstream and installed Linux trees stay read-only."""
from pathlib import Path
import os,shlex,json
a=Path(__file__).resolve().parents[1]
repo=a.parents[1]
w=Path(os.environ.get('ISIS_PORT_BUILD',repo/'tmp/isis-full')).resolve()
previous=repo/'tmp/isis-win-port'
linux=Path(os.environ.get('ISIS_LINUX_ROOT',Path.home()/'crater-envs/asp37')).resolve()
src=Path(os.environ.get('ISIS_SOURCE',previous/'sources/ISIS3-4f24a9ac5e51c736ba8822f9e3402ea26c721405/isis')).resolve()
host=Path(os.environ.get('ISIS_HOST_TOOLCHAIN',previous/'toolchain/usr')).resolve()
vendor=Path(os.environ.get('ISIS_PORT_VENDOR',previous/'zip-check/isis-windows-source/vendor')).resolve()
dep=w/'deps'
build=w/'build'
out=Path(os.environ.get('ISIS_PORT_INSTALL',w/'install')).resolve()
ucrt=dep/'ucrt64'
tool=host/'bin'
cc=str(tool/'clang-21')
cxx=str(tool/'clang++-21')
ar=str(tool/'x86_64-w64-mingw32-ar')
triple=f'--target=x86_64-w64-windows-gnu --sysroot={ucrt}'
defines='-D_UCRT -DWIN32_LEAN_AND_MEAN -DNOMINMAX -D_WIN32_WINNT=0x0A00 -DWINVER=0x0A00'
cpplink=f'{cxx} {triple} -fuse-ld=lld -Wl,--no-insert-timestamp -Wl,--gc-sections -Wl,-s'
basic=f'{triple} {defines} -Wno-everything -O1 -g0 -ffunction-sections -fdata-sections -fno-strict-aliasing -ffp-contract=off -ffile-prefix-map={w}=. -ffile-prefix-map={repo}=.'
cpp=f'{cxx} {basic} -std=c++20 -fms-extensions -fno-delayed-template-parsing -Wa,-mbig-obj'
for d in (build,out/'bin',out/'lib',w/'logs'):
    d.mkdir(exist_ok=True,parents=True)
