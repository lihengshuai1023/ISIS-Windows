"""Native GoogleTest groups with their own data and a local ISIS SPICE web service."""
from pathlib import Path
import contextlib,hashlib,json,os,re,secrets,shutil,tempfile,threading,time,zipfile
from http.server import BaseHTTPRequestHandler,HTTPServer
from urllib.parse import urlsplit,parse_qs
from driver import run_process,WIN

def rows(obj):
    tests={}
    for suite in obj['testsuites']:
        for t in suite['testsuite']:
            key=suite['name']+'.'+t['name']
            if key in tests or not re.fullmatch('[A-Za-z0-9_/]+[.][A-Za-z0-9_/]+',key):
                raise ValueError('Unexpected GoogleTest name '+key)
            tests[key]=t
    if obj['tests']!=len(tests):raise ValueError('Unexpected GoogleTest count')
    return tests

def discover(exe,env,cwd):
    req=run_process([str(exe),'--gtest_list_tests','--gtest_output=json:inventory.json'],cwd,env,240)
    (cwd/'inventory.log').write_text(req['text'],encoding='utf8')
    if req['exit']:raise RuntimeError('Could not list GoogleTest cases: '+req['text'][-650:])
    data=rows(json.loads((cwd/'inventory.json').read_bytes()))
    byfile={}
    for key,test in data.items():
        file=Path(test['file'].replace('\\','/')).stem
        if not re.fullmatch('[A-Za-z0-9_]+',file):raise ValueError(file)
        # These two source files exercise process-global plug-in registries
        # and bundle solvers. Give each test a new process and a clean temp
        # tree, consistent with CTest's individual GoogleTest discovery.
        if file in ('FunctionalTestsIsisminer','FunctionalTestsJigsaw'):
            file+='_'+hashlib.sha256(key.encode('ascii')).hexdigest()[:12]
        byfile.setdefault(file,[]).append(key)
    return {k:sorted(v) for k,v in sorted(byfile.items())}

def prepare(folder,env,db):
    root=folder.resolve()
    for name in ('tmp','home','cache'):(root/name).mkdir(exist_ok=True)
    local={k:v for k,v in env.items() if not k.upper().startswith(('GTEST_','GMOCK_','TEST_SHARD_'))}
    for key in ('XML_OUTPUT_FILE','ISIS_TEST_LOCAL_ENDPOINT','ISIS_WIN_IPCE_CONTENT','ISIS_WIN_GUI_TEST','ISIS_WIN_GUI_CASE',
                'ISIS_STABLE_WARP','ISIS_PIXEL_REFERENCES','ISIS_VALIDATION_FIXED_BIN','ISIS_VALIDATION_DB'):
        local.pop(key,None)
    local.update(TMP=str(root/'tmp'),TMPDIR=str(root/'tmp'),TEMP=str(root/'tmp'),TEMPORARY=(root/'tmp').as_posix(),
                 PWD=root.as_posix(),HOME=(root/'home').as_posix(),SPICEQL_CACHE_DIR=(root/'cache').as_posix())
    local['ISISTESTDATA']=(db.resolve().parents[2]/'validation/unit-data').as_posix()
    shutil.copyfile(db,root/'cache/spiceqldb.hdf')
    return local

@contextlib.contextmanager
def loopback(folder,env,enabled):
    replies=[]
    if not enabled:
        yield replies
        return
    token='/'+secrets.token_hex(16)
    binary=Path(env['ISISROOT'])/'bin'/('spiceserver.exe' if WIN else 'spiceserver')
    class Service(BaseHTTPRequestHandler):
        def log_message(self,*args):pass
        def do_POST(self):
            try:
                size=int(self.headers['Content-Length'])
                if urlsplit(self.path).path!=token or not 0<size<=1024*1024:
                    self.send_error(400)
                    return
                raw=self.rfile.read(size).decode('ascii')
                text=parse_qs(raw.lstrip('?'))['name'][0]
                if not re.fullmatch('[0-9A-Fa-f]+',text):raise ValueError('Unexpected request')
                xml=bytes.fromhex(text)
                label=bytes.fromhex(re.search(b'<label>(.*?)</label>',xml,re.S)[1].decode())
                if b'VIKING_ORBITER_1' not in label or b'VISUAL_IMAGING_SUBSYSTEM_CAMERA_B' not in label:
                    raise ValueError('Wrong Viking camera')
                with tempfile.TemporaryDirectory(dir=folder,prefix='server-') as area:
                    cwd=Path(area)
                    (cwd/'input.hex').write_text(text+'\n',encoding='ascii')
                    args=['from=input.hex','to=output.hex','tempfile=server.cub','checkversion=yes']
                    rc=run_process([str(binary),*args],cwd,env,600)
                    replies.append(dict(exit=rc['exit'],seconds=rc['seconds'],detail=rc['text'][-800:] if rc['exit'] else ''))
                    if rc['exit']:raise RuntimeError('spiceserver failed')
                    data=(cwd/'output.hex').read_bytes()
                    self.send_response(200)
                    self.send_header('Content-Type','text/plain')
                    self.send_header('Content-Length',str(len(data)))
                    self.end_headers()
                    self.wfile.write(data)
            except Exception as exc:
                replies.append(dict(error=str(exc)[:400]))
                self.send_error(500)
    with HTTPServer(('127.0.0.1',0),Service) as web:
        env['ISIS_TEST_LOCAL_ENDPOINT']='http://127.0.0.1:'+str(web.server_port)+token
        thread=threading.Thread(target=web.serve_forever,kwargs={'poll_interval':0.1},daemon=True)
        thread.start()
        try:yield replies
        finally:
            web.shutdown()
            thread.join(timeout=3)

class Workspace:
    """Use a single private fixture copy per sequential test lane. Reconcile
    the tree on each use so failed tests cannot damage the original data."""
    def __init__(self,base,archive):
        self.base=Path(tempfile.mkdtemp(dir=base,prefix='cp-'))
        self.archive=archive
        self.sizes={}
        with zipfile.ZipFile(archive) as z:
            for entry in z.infolist():
                name=entry.filename
                if (not name.startswith('data/') or re.search(r'[\\:*?"<>|]',name) or
                    any(s in ('','.','..') for s in name.split('/')) or
                    name in self.sizes):raise ValueError('Bad fixture entry: '+name)
                self.sizes[name]=entry.file_size
            if sum(self.sizes.values())>600*2**20 or len(self.sizes)!=727:raise ValueError('Unexpected C++ fixture inventory')
        self.stamps={}
    def reset(self):
        cwd=self.base
        if cwd.is_symlink() or not cwd.is_dir():raise ValueError('Invalid temporary directory')
        data=cwd/'data'
        for file in sorted(cwd.iterdir()):
            if file==data and not file.is_symlink() and file.is_dir():continue
            if file.is_dir() and not file.is_symlink():shutil.rmtree(file)
            else:file.unlink()
        if data.exists():
            for folder,dirs,files in os.walk(data,topdown=False):
                for name in dirs+files:
                    p=Path(folder)/name
                    rel=p.relative_to(cwd).as_posix()
                    if p.is_symlink():raise ValueError('Unexpected fixture link')
                    if p.is_dir():
                        if not any(p.iterdir()):p.rmdir()
                    elif rel not in self.sizes:p.unlink()
        with zipfile.ZipFile(self.archive) as z:
            for name,size in self.sizes.items():
                dst=cwd/name
                if dst.exists():
                    st=dst.stat()
                    if st.st_size==size and self.stamps.get(name)==st.st_mtime_ns:continue
                z.extract(name,cwd)
                self.stamps[name]=dst.stat().st_mtime_ns
        return cwd

def run_group(exe,workspace,env,db,group,tests,log,timeout=1800,*,disabled_diagnostic=False):
    start=time.monotonic()
    cwd=workspace.reset()
    local=prepare(cwd,env,db)
    if not tests or any(not re.fullmatch('[A-Za-z0-9_/]+[.][A-Za-z0-9_/]+',key) for key in tests):
        raise ValueError('Expected explicit GoogleTest names')
    if len(tests)!=len(set(tests)):raise ValueError('Duplicate GoogleTest names')
    args=[str(exe),'--gtest_color=no','--gtest_filter='+':'.join(tests),'--gtest_output=json:actual.json']
    if disabled_diagnostic:
        if not all('DISABLED_' in key for key in tests):raise ValueError('Diagnostic requires disabled names only')
        args.append('--gtest_also_run_disabled_tests')
    if len(args[2])>26000:raise ValueError('GoogleTest group too large')
    result=dict(group=group,ids=tests,status='FAIL',checks=0)
    with loopback(cwd,local,any('SpiceinitWeb' in key or 'SpiceinitHrscWeb' in key for key in tests)) as replies:
        rc=run_process(args,cwd,local,timeout)
    log.parent.mkdir(exist_ok=True,parents=True)
    log.write_text(rc['text'],encoding='utf8')
    result.update(exit=rc['exit'],seconds=round(time.monotonic()-start,3))
    if replies:result['loopback']=replies
    report=cwd/'actual.json'
    if rc['exit'] not in (0,1) or not report.is_file():
        result.update(reason='GoogleTest process exited '+str(rc['exit'])+' without complete results',
                      detail=rc['text'][-1000:])
        return result
    raw=json.loads(report.read_bytes())
    rows_by_id=rows(raw)
    if set(rows_by_id)!=set(tests):raise ValueError('Wrong test inventory in '+group)
    status={}
    issues={}
    assertions={}
    for key,v in rows_by_id.items():
        state=v.get('result')
        if v.get('failures'):
            status[key]='FAIL'
            # Keep every assertion, in order. The short description is only
            # for the console and the backwards-compatible report column.
            assertions[key]=[entry['failure'] for entry in v['failures']]
            issues[key]=assertions[key][0][:900]
        elif state in ('SKIPPED','SUPPRESSED') or v['status']=='NOTRUN':
            status[key]='DISABLED' if 'DISABLED_' in key else 'SKIP'
            if v.get('skipped'):issues[key]=str(v['skipped'])[:420]
        elif state=='COMPLETED' and v['status']=='RUN':status[key]='PASS'
        else:raise ValueError('Unexpected test state '+str(state))
    result.update(checks=len(status),cpp=status,issues=issues)
    if assertions:result['assertions']=assertions
    failed=sum(s=='FAIL' for s in status.values())
    skipped=sum(s=='SKIP' for s in status.values())
    if bool(failed)!=bool(rc['exit']):raise ValueError('Inconsistent process result')
    if failed or skipped:
        result.update(status='REVIEW',reason=f'{failed} upstream tests failed, {skipped} skipped')
    else:result['status']='PASS'
    return result
