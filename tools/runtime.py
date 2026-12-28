"""Materialize a movable, native Windows runtime. Validate PE imports recursively."""
from layout import *
from stage import update
from pe import resolve
import shutil,sys,hashlib
py='python3.14'
sites=out/'lib'/py/'site-packages'
op4=dep/'opencv4/ucrt64'
syslibs=set(('avrt evr dxva2 mscms advapi32 authz bcrypt cabinet cfgmgr32 comctl32 comdlg32 crypt32 cryptbase cryptsp d2d1 d3d11 d3d12 d3d9 dbghelp dnsapi dwmapi dwrite dxgi gdi32 glu32 hid imm32 iphlpapi kernel32 mf mfplat mfreadwrite mfuuid mpr msimg32 mswsock ncrypt netapi32 normaliz ntdll odbc32 odbccp32 ole32 oleacc oleaut32 opengl32 powrprof propsys psapi rpcrt4 secur32 setupapi shell32 shcore shlwapi user32 userenv usp10 uxtheme version winhttp wininet winmm winspool.drv wintrust wldap32 ws2_32 wtsapi32 xmllite').split())
def copy(source,dest):
    if dest.is_file() and source.stat().st_size==dest.stat().st_size and dest.stat().st_mtime_ns==source.stat().st_mtime_ns:return
    dest.parent.mkdir(parents=True,exist_ok=True)
    shutil.copy2(source,dest)
def tree(folder,dst,exclude=()):
    assert folder.is_dir(),folder
    for root,dirs,files in os.walk(folder):
        dirs[:]=[d for d in dirs if d not in exclude and d!='__pycache__']
        for f in files:
            if (f in exclude or (f.endswith('.pyd') and f.startswith(('_test','_tkinter','_ctypes_test','_xxtest'))) or
                f.endswith(('.so','.a','.pyc','.pyo','.so.1','.pdb'))):continue
            path=Path(root)/f
            if not path.is_file():continue
            copy(path,dst/path.relative_to(folder))
def plio_compat():
    # Python protobuf 7 removed FieldDescriptor.label. Only the repeated
    # distinction was needed by PLIO when serializing points and measures.
    dst=sites/'plio/io/io_controlnetwork.py'
    code=dst.read_text().replace('fields_by_name[attr].label == 3','fields_by_name[attr].is_repeated')
    assert code.count('fields_by_name[attr].is_repeated')==2
    update(dst,code)
def python():
    pure=linux/'lib/python3.13/site-packages'
    tree(ucrt/'lib'/py,out/'lib'/py,{'test','tests','__phello__','ensurepip','pip','idlelib','turtledemo','tkinter','psycopg2','pybind11','_pytest','pytest','_distutils_hack','distutils-precedence.pth','setuptools','imath.pyd','imathnumpy.pyd'})
    tree(dep/'ale/ale',sites/'ale')
    from ale_window import apply
    apply(sites/'ale')
    for p in ['pvl','spiceypy','yaml','jinja2','markupsafe','affine','plio','kalasiris']:
        if (pure/p).exists():tree(pure/p,sites/p,{'tests','test'})
    for p in ('pvl','spiceypy','ale','pyspiceql','pyyaml','jinja2','markupsafe','plio','kalasiris','affine'):
        for meta in pure.glob(p+'-*.dist-info'):
            tree(meta,sites/meta.name,{'RECORD','direct_url.json','INSTALLER'})
    copy(ucrt/'bin/python.exe',out/'bin/python.exe')
    f=sites/'kalasiris/kalasiris.py'
    code=f.read_text().replace('(bindir / entry.stem)', '(bindir / (entry.stem + ".exe"))').replace('os.access(bindir / entry.stem,', 'os.access(bindir / (entry.stem + ".exe"),')
    code=code.replace('cmd = [fn_name]', 'cmd = [str(Path(environ["ISISROOT"]) / "bin" / (fn_name+".exe"))]')
    code=code.replace('environ = {','environ = {**os.environ,')
    update(f,code)
    plio_compat()
    from extras import scripts
    scripts(sites)
    from python_types import metadata
    metadata(sites)
def fonts():
    source=Path(os.environ.get('ISIS_PORT_FONT','/usr/share/fonts/truetype/noto/NotoSans-Regular.ttf'))
    licensefile=Path(os.environ.get('ISIS_PORT_FONT_LICENSE','/usr/share/doc/fonts-noto-core/copyright'))
    copy(source,out/'share/fonts/NotoSans-Regular.ttf')
    copy(licensefile,out/'share/licenses/fonts-noto-core/copyright')
def qt():
    fonts()
    update(out/'bin/qt.conf', '[Paths]\nPrefix=..\nPlugins=3rdParty/plugins\nTranslations=share/qt6/translations\n')
    for kind in ['platforms','generic','iconengines','imageformats','multimedia','networkinformation','sqldrivers','styles','tls']:
        for p in (ucrt/'share/qt6/plugins'/kind).glob('*.dll'):
            copy(p,out/'3rdParty/plugins'/kind/p.name)
    for kind in ['gdal','proj','qt6/translations']: 
        if (ucrt/'share'/kind).is_dir():tree(ucrt/'share'/kind,out/'share'/kind)
    copy(out/'bin/UsGsAstro.dll',out/'lib/csmplugins/UsGsAstro.dll')
def dlls(extras=()):
    roots=[*out.rglob('*.pyd'),*out.rglob('*.exe'),*out.rglob('*.dll'),*extras]
    graph,missing=resolve(roots,[op4/'bin',ucrt/'bin',out/'bin'])
    for src in graph:
        if src.parent in (ucrt/'bin',op4/'bin'):copy(src,out/'bin'/src.name)
    print('PE files',len(graph),'libraries',sum(x.stat().st_size for x in graph)//1024**2,'MiB')
    missing={k:sorted(v) for k,v in missing.items() if k.removesuffix('.dll') not in syslibs}
    if missing:print('Unresolved',missing)
    assert not missing
if __name__=='__main__':
    if '--prepare' in sys.argv:
        python()
        qt()
    # All seven OpenCV libraries are linked by isis.dll. Resolve that graph
    # instead of loading unrelated multimedia modules with another Abseil ABI.
    dlls()
    modules={'libopencv_'+name+'-412.dll' for name in
             ('calib3d','core','features2d','flann','imgcodecs','imgproc','xfeatures2d')}
    actual={p.name for p in (out/'bin').glob('libopencv_*.dll')}
    if actual!=modules:raise ValueError('Unexpected OpenCV runtime. Use a fresh build directory: '+str(sorted(actual^modules)))
