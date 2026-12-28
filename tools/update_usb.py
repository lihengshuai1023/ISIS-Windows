"""Refresh only a verified, returned test kit on a small removable drive.

Archive the previous result directory, identities, and superseded files together.
Move identical files within the same mounted volume. Do not execute USB programs,
replace unknown entries or delete anything. Recheck all bytes before promotion.
"""
import argparse,collections,json,os,re,shutil,time
from pathlib import Path
from deploy import checked_copy,entries,filehash,flush,inspect,marker,stream

KIT='ISIS-Full-Test'
IDENTITY={'release.json','tests/plan.json','SHA256SUMS',marker.as_posix()}

def manifest(source):
    hashes={p.relative_to(source).as_posix():sha for p,sha in entries(source)}
    if 'SHA256SUMS' in hashes or any(p.startswith(('results/','work/')) for p in hashes):
        raise ValueError('Runtime contains a journal or a recursive hash')
    hashes['SHA256SUMS']=filehash(source/'SHA256SUMS')
    if not IDENTITY<=hashes.keys():raise ValueError('Unidentified deployment')
    return hashes

def listing(folder):
    if folder.is_symlink() or not folder.is_dir():raise ValueError('Invalid folder '+str(folder))
    files=set()
    for path in folder.rglob('*'):
        if path.is_symlink():raise ValueError('Unexpected link '+str(path))
        if path.is_file():files.add(path.relative_to(folder).as_posix())
        elif not path.is_dir():raise ValueError('Unexpected file type '+str(path))
    return files

def check_receipt(backup,prior):
    # The local return archive contains the journal and four release identities.
    data={}
    for line in (backup/'returned-SHA256SUMS').read_text(encoding='utf8').splitlines():
        h,sep,key=line.partition('  ')
        if (not sep or not re.fullmatch('[0-9a-f]{64}',h) or key in data or
            any(v in ('','.','..') for v in key.split('/')) or ':' in key or '\\' in key or
            not (key.startswith('results/') or key in IDENTITY)):
            raise ValueError('Invalid returned file receipt')
        file=backup/KIT/key
        if file.is_symlink() or not file.is_file() or filehash(file)!=h:
            raise ValueError('Local returned file changed '+key)
        data[key]=h
    if not IDENTITY<=data.keys() or 'results/LATEST.txt' not in data or any(prior[k]!=data[k] for k in IDENTITY):
        raise ValueError('Result archive does not identify the previous kit')
    return data

def identical(old,new):
    return {k for k in old.keys()&new.keys() if old[k]==new[k]}-IDENTITY

def move_shared(previous,temp,shared,guard):
    # One rename for every complete unchanged subtree. Partly moved subtrees
    # fall back to file moves, without overwriting anything after a power loss.
    subtree=collections.Counter()
    pending=listing(previous)
    for name in pending:
        for d in Path(name).parents:subtree[d]+=1
    counts=collections.Counter()
    for name in shared&pending:
        for d in Path(name).parents:counts[d]+=1
    done=set()
    for d in sorted(counts,key=lambda d:(len(d.parts),d.as_posix())):
        if not d.parts or any(parent in done for parent in d.parents):continue
        if counts[d]==subtree[d] and not (temp/d).exists():
            guard()
            (temp/d).parent.mkdir(exist_ok=True,parents=True)
            (previous/d).rename(temp/d)
            done.add(d)
    for name in sorted(shared&pending):
        if any(d in done for d in Path(name).parents):continue
        guard()
        target=temp/name
        if target.exists():raise FileExistsError(target)
        target.parent.mkdir(exist_ok=True,parents=True)
        (previous/name).rename(target)

def validate(path,expected,guard,progress='Readback'):
    if listing(path)!=set(expected):raise ValueError('Different file set in '+str(path))
    start=last=time.monotonic()
    count=total=0
    for name,sha in sorted(expected.items()):
        guard()
        file=path/name
        if stream(file)!=sha:raise ValueError('Checksum mismatch '+str(file))
        count+=1
        total+=file.stat().st_size
        now=time.monotonic()
        if now-last>45 or count==len(expected):
            print(progress,count,len(expected),total,'bytes',round(total/1.e6/(now-start),1),'MB/s',flush=True)
            last=now
    return total

def refresh(drive,existing,source,backup,proof,guard):
    old,new=manifest(existing),manifest(source)
    returned=check_receipt(backup,old)
    if not listing(source)==new.keys():raise ValueError('Local source file inventory changed')
    if any(new[k]==old[k] for k in IDENTITY):raise ValueError('Need a fresh kit identity')
    if json.loads((source/'release.json').read_bytes())['plan_sha256']!=new['tests/plan.json']:
        raise ValueError('Staged plan mismatch')
    if proof['bad'] or proof['stamps'].keys()!=(old|returned).keys():raise ValueError('Unverified previous media')
    if any(proof['stamps'][k][2]!=v for k,v in (old|returned).items()):raise ValueError('Wrong baseline')
    shared=identical(old,new)
    write={k:v for k,v in new.items() if k not in shared}
    root=drive/KIT
    archive=drive/('Previous-Results-'+old['release.json'][:10])/KIT
    temp=drive/(KIT+'.copying-'+new['release.json'][:10])
    guard()
    if archive.parent.exists() and (archive.parent.is_symlink() or not archive.is_dir()):
        raise ValueError('Unexpected archive folder')
    previous=archive if archive.exists() else root
    if archive.exists() and root.exists():raise ValueError('Two existing versions, nothing changed')
    if not all(filehash(previous/k)==v for k,v in returned.items()):
        raise ValueError('Returned batch or version has changed')
    if not temp.exists():
        if archive.exists():raise ValueError('Missing staging directory')
        temp.mkdir()
        checked_copy(source/marker,temp/marker,new[marker.as_posix()])
    if temp.is_symlink() or not (temp/marker).is_file() or filehash(temp/marker)!=new[marker.as_posix()]:
        raise ValueError('Unidentified staging directory')
    present=listing(temp)
    allowed={n+'.isis-uploading' for n in write}
    if not present<=new.keys()|allowed:raise ValueError('Unrelated files in staging')
    retained=listing(previous)
    moved=present&shared
    if (moved and not archive.exists()) or retained!=((old|returned).keys()-moved):
        raise ValueError('Previous release changed since precheck')
    for name in retained:
        st=(previous/name).stat()
        size,ns,_=proof['stamps'][name]
        if st.st_size!=size or st.st_mtime_ns!=ns:raise ValueError('Previous file changed '+name)
    unit=os.statvfs(drive).f_frsize
    needed=sum((((source/n).stat().st_size+unit-1)//unit)*unit for n in write if n not in present)
    if needed+128*2**20>shutil.disk_usage(drive).free:raise ValueError('Insufficient staging space')
    print('Use existing',len(shared),'write',len(write),'bytes allocated',needed,flush=True)
    last=time.monotonic()
    written=0
    for n,h in sorted(write.items()):
        guard()
        written+=checked_copy(source/n,temp/n,h,pending_readback=False)
        if time.monotonic()-last>30:
            print('Staged',written,'bytes',flush=True)
            last=time.monotonic()
    flush(drive)
    if listing(temp)!=write.keys()|moved:raise ValueError('Unexpected staged entries')
    for n,h in write.items():
        guard()
        if stream(temp/n)!=h:raise ValueError('Staging mismatch '+n)
    print('Verified staged files, preserving the previous run',flush=True)
    guard()
    if not archive.exists():
        archive.parent.mkdir()
        root.rename(archive)
        flush(drive)
    move_shared(archive,temp,shared,guard)
    for d in source.rglob('*'):
        if d.is_dir() and not d.is_symlink():(temp/d.relative_to(source)).mkdir(exist_ok=True,parents=True)
    (temp/'results').mkdir(exist_ok=True)
    if any((temp/'results').iterdir()):raise ValueError('Unexpected new results')
    flush(drive)
    total=validate(temp,new,guard)
    if listing(archive)!=(old|returned).keys()-shared:raise ValueError('Archive inventory changed')
    if not all(stream(archive/n)==h for n,h in returned.items()):raise ValueError('Archive contents changed')
    guard()
    if root.exists():raise FileExistsError(root)
    temp.rename(root)
    flush(drive)
    guard()
    if listing(root)!=new.keys() or not all(stream(root/n)==new[n] for n in IDENTITY):
        raise ValueError('Final path identity mismatch')
    print('VERIFIED',root,total,len(new),'archive',archive,'return files',len(returned),flush=True)

def main():
    p=argparse.ArgumentParser(description=__doc__)
    for key in ('drive','existing','source','backup','proof'):p.add_argument(key,type=Path)
    p.add_argument('--uuid',required=True)
    args=p.parse_args()
    drive=args.drive.absolute()
    dev=inspect(drive,args.uuid)
    inputs=[v.resolve(strict=True) for v in (args.existing,args.source,args.backup,args.proof)]
    if any(f.is_relative_to(drive) for f in inputs):raise ValueError('Local input required')
    def guard():
        if drive.stat().st_dev!=dev:raise ValueError('Device changed')
    refresh(drive,*inputs[:3],json.loads(inputs[3].read_bytes()),guard)
    inspect(drive,args.uuid)

if __name__=='__main__':main()
