"""Local, bounded rclone tests for the Windows data downloader. No network or user data."""
import json,subprocess

CAL=('calibration/a.cub','calibration/hint.txt')
KERNELS=('kernels/lsk/new.tls','kernels/ck/current.bc','kernels/fk/cam.tf','kernels/ck/older.bc',
         'ck/time.bc','dsk/shape.bds')
DEMO=CAL+KERNELS+('foo.cub','docs/view.lbl','misc/ignore.txt')
TESTS={
    'one':('demo',['--include=/kernels/lsk/new.tls'],KERNELS[:1]),
    'manual':('demo',['--include={ck/**,fk/**}'],KERNELS[1:5]),
    'no_kernels':('demo',['--no-kernels'],CAL+('foo.cub',)),
    'exclude':('demo',['--exclude=calibration/**','--filter=*.bds'],KERNELS[:-1]+('foo.cub',)),
    'repeat':('demo',['--include=/kernels/ck/current.bc','--include=/kernels/lsk/new.tls'],KERNELS[:2]),
    'priority':('demo',['--include=**','--no-kernels','--exclude=calibration/**','--exclude=*.txt'],('foo.cub','docs/view.lbl')),
    'all':('all',['--include=/foo.cub'],('foo.cub',)),
}
def selected(mission,items):
    return sorted(f'{key}/{name}'for key in (('demo','demo2')if mission=='all'else (mission,))for name in items)

def configuration(tool,folder):
    """Exercise the public Python entry point with the real bundled rclone."""
    import importlib.util, tempfile
    spec=importlib.util.spec_from_file_location('downloadIsisData',tool)
    did=importlib.util.module_from_spec(spec)
    spec.loader.exec_module(did)
    found=did.rclone('listremotes',redirect_stderr=True)[0].decode('utf-8').splitlines()
    if not {'mro:','lro:','base:'}<=set(found):raise ValueError('Bad default configuration')
    local=folder/'临时 数据'
    item=local/'轨道 样例.txt'
    local.mkdir()
    item.write_bytes(b'local')
    cfg='[example]\ntype = alias\nremote = '+local.as_posix()+'\n'
    temp=folder/'inline'
    temp.mkdir()
    old=tempfile.tempdir
    try:
        tempfile.tempdir=str(temp)
        selected=did.rclone('lsf',config=cfg,extra_args=['example:','--files-only'],
                            redirect_stderr=True)[0].decode('utf-8').splitlines()
        if selected!=[item.name] or any(temp.iterdir()):raise ValueError('Inline config or cleanup')
        try:
            did.rclone('lsf',config=cfg,extra_args=['example:missing','--retries=1','--low-level-retries=1'],
                       redirect_stderr=True)
        except subprocess.CalledProcessError as exc:
            if (exc.returncode!=3 or not exc.stderr or 'missing' in str(exc)
                    or any(temp.iterdir())):raise ValueError('Missing directory or temporary file')
        else:raise ValueError('Unexpected success on a missing directory')
    finally:
        tempfile.tempdir=old
    return dict(default=True,unicode_file=item.name,missing_directory=3,cleanup=True)

def validate(data,api=False):
    if api and data.get('api')!=dict(default=True,unicode_file='轨道 样例.txt',missing_directory=3,cleanup=True):
        raise ValueError('Inconsistent Python rclone report')
    expect={name:selected(mission,items)for name,(mission,_,items)in TESTS.items()}
    if (data['copies']!=expect or data['listed']!=1 or data['size_bytes']!=len(KERNELS[0].encode()) or
            data['empty_include_rejected'] is not True or data['sync_preview_written']!=0):
        raise ValueError('Inconsistent file selection report')

def run(root,folder):
    source=folder/'fixtures'
    folder.mkdir(exist_ok=False)
    for item in DEMO:
        p=source/item
        p.parent.mkdir(parents=True,exist_ok=True)
        p.write_bytes(item.encode())
    cfg=folder/'local.conf'
    cfg.write_text(''.join(f'[{key}]\ntype = alias\nremote = {source.as_posix()}\n'for key in ('demo','demo2')),
                   encoding='utf8')
    tool=root/'bin/downloadIsisData.py'
    def invoke(label,mission,args,code=0):
        target=folder/label
        proc=subprocess.run([str(root/'bin/python.exe'),'-I','-B','-X','utf8',str(tool),mission,str(target),
                  '--config',str(cfg),'-n','1',*args],cwd=folder,stdin=subprocess.DEVNULL,
                  stdout=subprocess.PIPE,stderr=subprocess.PIPE,timeout=240)
        if proc.returncode!=code:raise ValueError((label,proc.returncode,proc.stderr[-620:]))
        copied=[]
        for path in sorted(target.rglob('*')):
            if not path.is_file():continue
            key=path.relative_to(target).as_posix()
            if path.read_bytes()!=key.split('/',1)[1].encode():raise ValueError('Unexpected file contents '+key)
            copied.append(key)
        text=proc.stdout.decode('utf8','replace')
        return sorted(copied),text
    counts={}
    for name,(mission,args,items) in TESTS.items():
        values,_=invoke(name,mission,args)
        if values!=selected(mission,items):raise ValueError((name,values))
        counts[name]=values
        print(name,len(values),'local files',flush=True)
    opts=['--include=/'+KERNELS[0]]
    files,listing=invoke('list','demo',['-c','ls',*opts])
    if files or listing.count(KERNELS[0])!=1:raise ValueError('Bad local listing '+listing[-180:])
    files,size=invoke('size','demo',['-c','size','--json',*opts])
    # rclone may print progress on the same output stream.
    first=size.find('{"')
    if files or first<0:raise ValueError('Bad local size response '+size[-180:])
    info,_=json.JSONDecoder().raw_decode(size[first:])
    if info['count']!=1:raise ValueError('Wrong number of local objects')
    files,_=invoke('preview','demo',['-c','sync','--dry-run',*opts])
    invalid,_=invoke('invalid','demo',['--include'],2)
    proof=dict(copies=counts,listed=1,size_bytes=info['bytes'],empty_include_rejected=not invalid,sync_preview_written=len(files))
    proof['api']=configuration(tool,folder)
    validate(proof,True)
    return proof
