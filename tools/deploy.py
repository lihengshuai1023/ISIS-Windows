"""Copy verified files to a new directory on a selected removable exFAT device.
Never merge with existing releases. The local token allows resuming our own transfer.
"""
from layout import *
import argparse,subprocess,shutil,hashlib,re,secrets,sys,time
sys.path.insert(0,str(a/'tests'))
from verify_package import entries
from package_identity import filehash
chunk=2**20
marker=Path('validation/copy-id.txt')
def write_marker(target,record):
    if not record.exists():
        with record.open('x',encoding='ascii') as f:f.write('ISIS native Windows USB copy '+secrets.token_hex(24)+'\n')
    data=record.read_bytes()
    assert re.fullmatch(rb'ISIS native Windows USB copy [0-9a-f]{48}\n',data)
    if target.exists():
        if not target.is_file() or target.read_bytes()!=data:raise ValueError('Wrong transfer ID')
    else:
        target.parent.mkdir(exist_ok=True,parents=True)
        with target.open('xb') as f:f.write(data)
def inspect(drive,uuid):
    if not re.fullmatch('[A-Fa-f0-9]{4}-[A-Fa-f0-9]{4}',uuid):raise ValueError('Unexpected volume ID')
    if not drive.is_mount() or drive.is_symlink():raise ValueError('Need a mounted volume root')
    args=['findmnt','--json','--mountpoint',drive,'-o','UUID,TARGET,FSTYPE,SOURCE,OPTIONS']
    info,=json.loads(subprocess.check_output(args))['filesystems']
    if (info['uuid']!=uuid or info['target']!=str(drive) or info['fstype']!='exfat' or
        'rw' not in info['options'].split(',')):raise ValueError('Volume is not the requested writable exFAT device')
    path=info['source']
    if not re.fullmatch('/dev/sd[a-z]+[0-9]+',path):raise ValueError(path)
    if 'usb' not in subprocess.check_output(['lsblk','-snro','TRAN',path],text=True).split():raise ValueError('Not USB')
    return drive.stat().st_dev
def stream(path):
    with path.open('rb') as f:
        # The final pass follows sync -f. Ask the kernel to evict clean
        # pages for this file before the read, including short files written
        # recently. This is an advisory hint and only affects this file.
        os.posix_fadvise(f.fileno(),0,0,os.POSIX_FADV_DONTNEED)
        digest=hashlib.file_digest(f,'sha256').hexdigest()
        os.posix_fadvise(f.fileno(),0,0,os.POSIX_FADV_DONTNEED)
        return digest
def checked_copy(src,dst,sha,*,pending_readback=False):
    if dst.exists():
        if dst.is_file() and not dst.is_symlink() and src.stat().st_size==dst.stat().st_size:
            # Files from an earlier phase never get overwritten. The mandatory
            # byte-for-byte readback after sync checks each of them once.
            if not pending_readback and stream(dst)!=(sha or filehash(src)):
                raise ValueError('Previous copy differs '+str(dst))
            return 0
        raise ValueError('Refusing to overwrite '+str(dst))
    dst.parent.mkdir(exist_ok=True,parents=True)
    tmp=dst.with_name(dst.name+'.isis-uploading')
    digest=hashlib.sha256()
    size=src.stat().st_size
    # A partial file may be resumed only if its entire prefix is identical.
    with src.open('rb') as fin:
        start=0
        if tmp.exists():
            if tmp.is_symlink() or tmp.stat().st_size>size:raise ValueError(tmp)
            with tmp.open('rb') as prior:
                while s:=prior.read(chunk):
                    if fin.read(len(s))!=s:raise ValueError('Partial prefix mismatch '+str(tmp))
                    digest.update(s)
                    start+=len(s)
        with tmp.open('ab' if start or tmp.exists() else 'xb') as fout:
            while part:=fin.read(chunk):
                digest.update(part)
                fout.write(part)
            if size>=4*chunk:
                fout.flush()
                os.fsync(fout.fileno())
                os.posix_fadvise(fout.fileno(),0,0,os.POSIX_FADV_DONTNEED)
    if tmp.stat().st_size!=size or (sha and sha!=digest.hexdigest()):raise ValueError('Source changed '+str(src))
    if dst.exists():raise FileExistsError(dst)
    tmp.rename(dst)
    return size-start
def select(source):
    for key in ('data','samples'):
        for p in sorted((source/key).rglob('*')):
            if p.is_symlink():raise ValueError(p)
            if not p.is_file() or p.stat().st_size<4*chunk:continue
            name=p.relative_to(source).as_posix()
            if key=='data' and p.suffix.lower() not in ('.cub','.raw','.tab','.bc','.bsp'):continue
            if key=='samples' and not name.startswith(('samples/fixtures/','samples/nac/','samples/network/','samples/upstream/')):continue
            yield p,p.name if name.startswith('samples/fixtures/') else None
def staged(source):
    # Only pre-stage science files bound to a sealed local runtime.
    # The yet-to-be-published evidence and any results stay on the host.
    metadata=json.loads((source/'release.json').read_bytes())
    index=source/'validation/science-data.json'
    if filehash(index)!=metadata['science_data']['sha256']:raise ValueError('Science inventory mismatch')
    files=json.loads(index.read_bytes())
    if len(files)!=metadata['science_data']['files']:raise ValueError('Incomplete science data inventory')
    for name,(size,sha) in sorted(files.items()):
        if (not name.startswith(('data/','samples/','validation/pixels/','validation/class-data/')) or '\\' in name or ':' in name
                or any(p in ('','.','..') for p in name.split('/'))):raise ValueError(name)
        p=source/name
        if not re.fullmatch('[0-9a-f]{64}',sha) or p.stat().st_size!=size:raise ValueError(name)
        yield p,sha
    for f in sorted((source/'validation/unit-data').rglob('*')):
        if f.is_file():yield f,filehash(f)
    for name in ('validation/cpp-data.zip',):
        yield source/name,filehash(source/name)

def flush(path):
    subprocess.run(['sync','-f',path],check=True)
def copy(args):
    drive=args.drive.resolve(strict=True)
    source=args.source.resolve(strict=True)
    if source.is_relative_to(drive):raise ValueError('Source must be local')
    uuid=args.uuid
    record=build/('transfer-'+uuid+'.txt')
    phase='preload' if args.preload else 'science' if args.stage else 'release'
    part=drive/'ISIS-Full-Test.copying'
    final=drive/'ISIS-Full-Test'
    if args.preload:data=list(select(source))
    elif args.stage:data=list(staged(source))
    else:data=[*entries(source),(source/'SHA256SUMS',filehash(source/'SHA256SUMS'))]
    if not data:raise ValueError('No files')
    if not args.preload:
        if not record.is_file() or record.read_bytes()!=(source/marker).read_bytes():raise ValueError('Transfer ID mismatch')
    total=sum(p.stat().st_size for p,_ in data)
    print(phase,len(data),'files',total,'bytes',flush=True)
    if args.dry_run:return
    dev=inspect(drive,uuid)
    if final.exists():raise FileExistsError(final)
    if part.exists():
        if part.is_symlink() or not record.is_file() or not (part/marker).is_file():raise FileExistsError(part)
    else:part.mkdir()
    write_marker(part/marker,record)
    if args.preload:write_marker(source/marker,record)
    cluster=os.statvfs(drive).f_frsize
    required=0
    for p,sha in data:
        if p.is_symlink() or not p.resolve().is_relative_to(source) or not p.is_file():raise ValueError('Unsafe source '+str(p))
        if not (part/p.relative_to(source)).is_file():required+=((p.stat().st_size+cluster-1)//cluster)*cluster
    if shutil.disk_usage(drive).free<required+2**30:raise ValueError('Insufficient space')
    started=time.monotonic()
    transferred=0
    last=0
    for n,(srcpath,sha) in enumerate(data,1):
        dest=part/srcpath.relative_to(source)
        if part.stat().st_dev!=dev:raise ValueError('Device changed')
        transferred+=checked_copy(srcpath,dest,sha,pending_readback=True)
        now=time.monotonic()
        if n==len(data) or now-last>=30:
            print('Copy',n,len(data),transferred,'bytes',round(transferred/(now-started)/1e6,2),'MB/s',flush=True)
            last=now
    flush(drive)
    if args.preload or args.stage:
        print('Large public data staged. Verification follows with the full manifest.',flush=True)
        return
    for folder in source.rglob('*'):
        if folder.is_dir() and not folder.is_symlink() and folder.relative_to(source).parts[0]!='results':
            (part/folder.relative_to(source)).mkdir(exist_ok=True,parents=True)
    # Keep the report directory empty. The Windows launcher can use it even
    # if the user can write files but cannot create directories in the root.
    (part/'results').mkdir(exist_ok=True)
    if any((part/'results').iterdir()):raise ValueError('Results directory must be empty on first deployment')
    present={p.relative_to(part).as_posix() for p in part.rglob('*') if p.is_file()}
    expected={p.relative_to(source).as_posix() for p,_ in data}
    if expected!=present:raise ValueError('Unexpected files '+str(sorted(expected^present))[:300])
    inspect(drive,uuid)
    read_started=time.monotonic()
    checked=0
    for i,(p,sha) in enumerate(data,1):
        dest=part/p.relative_to(source)
        if stream(dest)!=sha:raise ValueError('Readback mismatch '+str(dest))
        checked+=p.stat().st_size
        if i==len(data) or i%500==0 or time.monotonic()-last>=30:
            print('Readback',i,len(data),checked,'of',total,'bytes',round(checked/max(time.monotonic()-read_started,0.001)/1e6,2),'MB/s',flush=True)
            last=time.monotonic()
    if final.exists() or inspect(drive,uuid)!=dev:raise ValueError('Destination changed')
    part.rename(final)
    flush(drive)
    if filehash(final/'SHA256SUMS')!=filehash(source/'SHA256SUMS'):raise ValueError('Manifest differs after rename')
    print('USB verified',final,len(data),'files',total,'bytes',flush=True)
if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('source',type=Path)
    p.add_argument('drive',type=Path)
    p.add_argument('uuid')
    mode=p.add_mutually_exclusive_group()
    mode.add_argument('--preload',action='store_true')
    mode.add_argument('--stage',action='store_true',help='Copy sealed science files without publishing the release')
    p.add_argument('--dry-run',action='store_true')
    copy(p.parse_args())
