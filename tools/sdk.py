"""Create an optional, separate Windows-hosted SDK for the native ISIS DLL."""
from layout import *
from pe import resolve
from stage import update
from runtime import syslibs
from bootstrap import sha
import argparse,zipfile,hashlib,re,subprocess,shutil,tarfile

extra=build/'sdk-extra'
def prepare(fetch):
    import packages
    for filename,meta in json.loads((a/'sdk.lock.json').read_bytes()).items():
        package=w/'net'/filename
        if fetch and not package.exists():
            packages.fetch((filename,dict(filename=filename,**meta)))
        if sha(package)!=meta['sha256']:raise ValueError('Input mismatch '+filename)
        with tarfile.open(package,'r|*') as z:
            z.extractall(extra,members=(x for x in z if x.name.startswith('ucrt64/')),filter='data')

def populate(dest):
    if dest.is_relative_to(out) or dest==out:raise ValueError('Keep the SDK separate from the runtime')
    dest.mkdir(exist_ok=True,parents=True)
    def item(source,rel):
        target=dest/rel
        if not source.is_file():raise ValueError('Missing source '+str(source))
        target.parent.mkdir(exist_ok=True,parents=True)
        if target.exists() and source.samefile(target):return
        if source.suffix in ('.o','.a') or source.is_relative_to(build/'gen'):
            shutil.copyfile(source,target)
        elif target.exists():
            if sha(source)!=sha(target):raise FileExistsError('Use a fresh SDK staging tree for updates '+str(target))
        else:
            # Copies stay independent of the build tree even for generated headers.
            shutil.copy2(source.resolve(strict=True),target)
    def folder(p,rel):
        if not p.is_dir():raise FileNotFoundError(p)
        for f in sorted(p.rglob('*')):
            if f.is_file():item(f,Path(rel)/f.relative_to(p))
    add=extra/'ucrt64'
    binutils=add/'bin'
    tools=[ucrt/'bin/g++.exe',ucrt/'bin/gcc.exe',*sorted((ucrt/'lib/gcc').rglob('*.exe')),
          *[binutils/(n+'.exe')for n in ('as','ld','windres','ar','objcopy','strip','objdump','nm','ranlib')]]
    graph,missing=resolve(tools,[ucrt/'bin',binutils])
    if any(k.removesuffix('.dll') not in syslibs for k in missing):raise ValueError(sorted(missing))
    for f in graph:
        if f.parent in (binutils,ucrt/'bin'):item(f,'ucrt64/bin/'+f.name)
    for name in ('libstdc++-6.dll','libwinpthread-1.dll','libgcc_s_seh-1.dll'):
        item(ucrt/'bin'/name,'ucrt64/bin/'+name)
    folder(ucrt/'lib/gcc','ucrt64/lib/gcc')
    folder(ucrt/'include','ucrt64/include')
    top=sorted((w/'net').glob('mingw-w64-ucrt-x86_64-crt-*.pkg.tar.zst'))
    if len(top)!=1:raise ValueError(top)
    lock=json.loads((a/'packages.lock.json').read_bytes())
    if sha(top[0])!=lock[top[0].name]['sha256']:raise ValueError(top[0])
    with tarfile.open(top[0],'r|*') as z:
        for f in z:
            if f.name.startswith('ucrt64/lib/') and f.name.endswith(('.o','.a')) and f.isfile():
                item(dep/f.name,f.name)
    for f in (ucrt/'lib').glob('lib*.a'):
        if f.name.startswith(('libstdc++','libmingw','libgcc','libwinpthread','libpthread','libmoldname','libucrt','libmsvcr','libssp')):
            item(f,'ucrt64/lib/'+f.name)
    folder(add/'share/licenses','licenses/compiler-extra')
    folder(ucrt/'share/licenses','licenses/compiler')
    folder(dep/'opencv4/ucrt64/share/licenses','licenses/opencv4')
    for p in (build/'inc').iterdir():
        if p.is_file():item(p,'include/isis/'+p.name)
        if p.is_dir():folder(p.resolve(),Path('include')/p.name)
    for p in (build/'gen').glob('*.h'):item(p,'include/isis/'+p.name)
    for p in (a/'src').glob('*.h'):item(p,'include/isis/'+p.name)
    for p in (a/'src').glob('*.inc'):item(p,'include/isis/'+p.name)
    for p in (dep/'csm').glob('*.h'):item(p,'include/csm/'+p.name)
    for p in (dep/'nn/nn').glob('*.h'):item(p,'include/nn/'+p.name)
    folder(linux/'include/eigen3','include/eigen3')
    folder(vendor/'cspice/include','include/cspice')
    folder(dep/'ale/include','include')
    folder(dep/'spiceql/SpiceQL/include','include/spiceql')
    folder(dep/'usgscsm/include','include')
    folder(dep/'opencv4/ucrt64/include/opencv4','include/opencv4')
    for f in ('libisis.dll.a','libcsm.dll.a','libcspice.dll.a','libisisangles.dll.a','libusgscsm.dll.a',
              'libale.a','libspiceql.a','libnn.a'):item(build/f,'lib/'+f)
    for f in ('manifest.o','win_main.o','window_probe.o'):item(build/'support'/f,'lib/'+f)
    for lib in shlex.split((build/'libs.rsp').read_text()):
        if lib.startswith('/') and lib.endswith('.a'):item(Path(lib),'lib/'+Path(lib).name)
    for app in ('stats','spiceinit','campt'):
        source=build/'stage/isis/src/base/apps'/app/'main.cpp'
        item(source,'examples/'+app+'.cpp')
    qt='Core Core5Compat Widgets Gui OpenGL OpenGLWidgets Xml Network Sql PrintSupport Concurrent Test Svg Multimedia MultimediaWidgets Qml Quick WebChannel SvgWidgets'.split()
    flags='-std=c++20 -O1 -ffp-contract=off -fno-strict-aliasing -fms-extensions -Wa,-mbig-obj '+defines
    flags+=' -DISIS_LITTLE_ENDIAN=1 -DUSE_UNSTABLE_GEOS_CPP_API=1 -D_USE_MATH_DEFINES -DQT_NO_DEBUG -DNDEBUG '
    flags+=' -DQWT_DLL -DBT_USE_DOUBLE_PRECISION -DPROTOBUF_USE_DLLS -DABSL_CONSUME_DLL'
    flags+=' -DQT_DISABLE_DEPRECATED_BEFORE=0x050000 -D__STDC_FORMAT_MACROS -D__STDC_LIMIT_MACROS -D__STDC_CONSTANT_MACROS'
    flags+=' -D_FILE_OFFSET_BITS=64'
    # On Windows <process.h> is the CRT header, and the ISIS class lives
    # in "Process.h". Keep project headers out of the system-header search.
    flags+=' -iquote include/isis'
    dirs=['include','include/ale','include/csm','include/cspice','include/usgscsm','include/nn',
          'include/tnt','include/eigen3','include/opencv4','ucrt64/include/qt6',
          *['ucrt64/include/qt6/Qt'+q for q in qt],'ucrt64/include/qwt-qt6','ucrt64/include/suitesparse','ucrt64/include/bullet']
    flags+=' '+' '.join('-I'+name for name in dirs)+' -idirafter include/spiceql'
    link='-municode -Wl,--no-insert-timestamp -Wl,--stack,33554432 -Wl,--gc-sections -Wl,-s'
    # MSYS2 GCC includes default-manifest.o automatically for EXE links.
    item(build/'support'/'manifest.o','ucrt64/lib/default-manifest.o')
    link+=' lib/win_main.o lib/window_probe.o -Llib -lisis -lQt6Widgets -lQt6Gui -lQt6Core -lQt6Core5Compat -lQt6Xml -lQt6Network -lcsm -lcspice -lisisangles -lxerces-c -lwinpthread'
    update(dest/'compile.rsp','\n'.join(flags.split())+'\n')
    update(dest/'link.rsp','\n'.join(link.split())+'\n')
    from sdk_apps import stage as add_commands
    commands=add_commands(dest,item)
    info={'commands':len(commands),'target':'x86_64-w64-mingw32 UCRT','isis.dll':sha(out/'bin/isis.dll'),'examples':['stats','spiceinit','campt']}
    update(dest/'sdk-info.json',json.dumps(info,indent=1)+'\n')
    for f in (a/'sdk').glob('*'):
        if f.is_file():
            text=f.read_text(encoding='utf8').replace('\n','\r\n')
            update(dest/f.name,text.encode('utf-8-sig' if f.suffix=='.txt' else 'utf8'))
    print('SDK files staged in',dest,flush=True)
def pack(root,dest):
    paths={}
    entries={}
    for file in sorted(root.rglob('*')):
        if file.is_symlink():raise ValueError(file)
        if not file.is_file():continue
        name=file.relative_to(root).as_posix()
        if name.split('/')[0] in ('out','logs'):continue
        if re.search(r'[\\"<>?|:*]',name) or len(name)>203:raise ValueError(name)
        if name.lower() in paths:raise ValueError((name,paths[name.lower()]))
        if any(p.endswith((' ','.')) or re.fullmatch(r'(?i)(?:PRN|CON|AUX|NUL|LPT\d|COM\d)(?:\..*)?',p)for p in name.split('/')):raise ValueError(name)
        paths[name.lower()]=name
        entries[name]=file
    temp=dest.with_suffix('.writing')
    with zipfile.ZipFile(temp,'w',compression=zipfile.ZIP_DEFLATED,compresslevel=3)as z:
        for k,path in entries.items():z.write(path,'ISIS-GCC/'+k)
    with zipfile.ZipFile(temp)as z:
        if z.testzip():raise ValueError('Bad SDK archive')
    temp.replace(dest)
    print(len(entries),'files',dest.stat().st_size,'bytes',sha(dest),flush=True)
if __name__=='__main__':
    parser=argparse.ArgumentParser()
    parser.add_argument('directory',type=Path)
    parser.add_argument('--archive',type=Path)
    parser.add_argument('--fetch',action='store_true')
    args=parser.parse_args()
    prepare(args.fetch)
    populate(args.directory.resolve())
    if args.archive:pack(args.directory.resolve(),args.archive.resolve())
