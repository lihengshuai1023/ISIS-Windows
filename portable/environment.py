"""Configure a private native ISIS shell and index an external ISISDATA tree.
Never invoke commands from the data directory and never update the bundled index.
"""
from pathlib import Path
import os,sys,hashlib,subprocess,tempfile,json,argparse,datetime,functools,re
ROOT=Path(__file__).resolve().parent.parent
BIN=ROOT/'bin'
HDF='spiceqldb.hdf'
MAGIC=b'\x89HDF\r\n\x1a\n'

@functools.lru_cache(maxsize=8)
def mission_keys(root):
    # Windows environment keys are case-insensitive. A shell variable like
    # BASE must not override the $base path inside a selected ISIS data set.
    prefs=(root/'IsisPreferences').read_text(encoding='utf8')
    keys=re.findall(r'(?im)^\s*(\w+)\s*=\s*\$ISISDATA(?:/|[\r\n])',prefs)
    if 'base' not in {key.casefold()for key in keys}:raise ValueError('Missing Base in IsisPreferences')
    return frozenset(key.upper() for key in keys)

def clear_data_aliases(env,root):
    for key in mission_keys(root):env.pop(key,None)

def set_root(data):
    data=Path(data).expanduser().resolve(strict=True)
    if not data.is_dir():raise ValueError('Expected the folder containing base and the mission directories')
    if data != ROOT/'data' and not (data/'base/kernels').is_dir():
        raise ValueError('Missing base/kernels. Choose the parent of base and the mission directories.')
    clear_data_aliases(os.environ,ROOT)
    for k in ['PYTHONPATH','PYTHONHOME','QT_PLUGIN_PATH','QT_QPA_PLATFORM_PLUGIN_PATH',
              'SPICEQL_CACHE_DIR','SPICEQL_CONFIG_DIR','GDAL_DRIVER_PATH']:
        os.environ.pop(k,None)
    os.environ.update(ISISROOT=ROOT.as_posix(),CONDA_PREFIX=ROOT.as_posix(),ISISDATA=data.as_posix(),
        SPICEROOT=data.as_posix(),ALESPICEROOT=data.as_posix(),HOME=Path.home().as_posix(),
        PATH=str(BIN)+';'+os.environ.get('PATH',''),OPENBLAS_NUM_THREADS='1',
        PYTHONUTF8='1',PYTHONNOUSERSITE='1',PYTHONDONTWRITEBYTECODE='1',PYTHONSAFEPATH='1',
        QT_PLUGIN_PATH=(ROOT/'3rdParty/plugins').as_posix(),GDAL_DATA=(ROOT/'share/gdal').as_posix(),
        PROJ_DATA=(ROOT/'share/proj').as_posix(),CSPICE_SHARED_LIB=(BIN/'libcspice.dll').as_posix(),
        CURL_CA_BUNDLE=(ROOT/'lib/python3.14/site-packages/certifi/cacert.pem').as_posix())
    return data

def cache_name(data):
    # Index locations depend on both the data root and the supplied database format.
    dest=Path(os.environ.get('LOCALAPPDATA') or (Path.home()/'AppData/Local'))/'ISIS'/'SpiceQL'
    ident=hashlib.sha256(('ISIS10-v1:'+os.path.normcase(str(data))).encode('utf8')).hexdigest()[:24]
    return dest/ident

def check_database(file):
    if not file.is_file() or file.stat().st_size<512:return False
    with file.open('rb') as stream:return stream.read(8)==MAGIC

def rebuild(data,cache,missions=()):
    if cache.resolve()==(ROOT/'etc/SpiceQL').resolve():
        raise ValueError('The supplied database is read-only. Choose a separate data directory.')
    cache.mkdir(parents=True,exist_ok=True)
    print('Indexing local kernel files. This may take several minutes.',flush=True)
    # Use a temporary sibling on the same volume. os.replace leaves the
    # previously valid database in place on a failed scan or sharing violation.
    with tempfile.TemporaryDirectory(prefix='index-',dir=cache) as tmp:
        try:
            os.environ['SPICEQL_CACHE_DIR']=Path(tmp).as_posix()
            import pyspiceql as q
            q.create_database(list(missions))
            f=Path(tmp)/HDF
            if not check_database(f):raise RuntimeError('SpiceQL did not produce a readable HDF5 file')
            with f.open('rb') as stream:sha=hashlib.file_digest(stream,'sha256').hexdigest()
            tag=Path(tmp)/'source.json'
            tag.write_text(json.dumps(dict(root=data.as_posix(),missions=list(missions),sha256=sha,
                built=datetime.datetime.now(datetime.timezone.utc).isoformat()),indent=1),encoding='utf8')
            os.replace(f,cache/HDF)
            os.replace(tag,cache/tag.name)
        finally:os.environ['SPICEQL_CACHE_DIR']=cache.as_posix()
    print('Index ready:',cache/HDF,flush=True)

def configure(folder,force=False):
    if folder.resolve()==ROOT/'data':
        if force:raise ValueError('Pass an external ISIS data directory.')
        (ROOT/'data').mkdir(exist_ok=True)
        data=set_root(folder)
        cache=cache_name(data)
        cache.mkdir(parents=True,exist_ok=True)
        print('Basic mode: no mission data. For mission tools open with an external data folder.')
    else:
        data=set_root(folder)
        cache=cache_name(data)
        if force or not check_database(cache/HDF):rebuild(data,cache)
    os.environ['SPICEQL_CACHE_DIR']=cache.as_posix()
    return data,cache

def smoke():
    with tempfile.TemporaryDirectory(prefix='isis-smoke-') as d:
        folder=Path(d)
        (folder/'input.raw').write_bytes(bytes(range(1,101)))
        def call(name,*args):
            return subprocess.run([str(BIN/name),*args],cwd=folder,check=True,timeout=90,
                stdout=subprocess.PIPE,stderr=subprocess.STDOUT,text=True,errors='replace').stdout
        try:
            call('raw2isis.exe','from=input.raw','to=demo.cub','samples=10','lines=10',
                 'bands=1','bittype=unsignedbyte','byteorder=lsb')
            report=call('stats.exe','from=demo.cub')
            print(report)
            if not re.search(r'(?im)^\s*Average\s*=\s*50[.]50*\s*$',report):
                raise RuntimeError('Expected average 50.5')
        except subprocess.CalledProcessError as exc:
            print(exc.stdout)
            raise
    print('PASS: raw2isis + stats, 10 x 10, mean = 50.5')
    return 0

def main():
    p=argparse.ArgumentParser()
    p.add_argument('folder',nargs='?',type=Path,default=ROOT/'data')
    p.add_argument('--reindex',action='store_true')
    p.add_argument('--check',action='store_true')
    p.add_argument('--smoke',action='store_true')
    p.add_argument('--viewer',action='store_true')
    opt=p.parse_args()
    if os.name!='nt':raise RuntimeError('Use the supplied Windows interpreter')
    import ctypes
    ctypes.windll.kernel32.SetDllDirectoryW('')
    with os.add_dll_directory(str(BIN)):
        data,cache=configure(opt.folder,opt.reindex)
        print('Native ISIS x64')
        print('ISISROOT =',ROOT)
        print('ISISDATA =',data)
        print('SPICEQL_CACHE_DIR =',cache)
        if opt.smoke:return smoke()
        if opt.check or opt.reindex:return 0
        work=ROOT/'work'
        work.mkdir(exist_ok=True)
        if opt.viewer:return subprocess.call([str(BIN/'qview.exe'),'-new'],cwd=work)
        print('Try: stats -help   or   qview -new')
        print('Type exit to close this shell.',flush=True)
        return subprocess.call([os.environ['COMSPEC'],'/d','/k'],cwd=work)
if __name__=='__main__':sys.exit(main())
