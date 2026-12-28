"""Read every byte listed in the distribution checksums. Never execute manifest entries."""
import hashlib,re,sys,os
from pathlib import Path,PurePosixPath,PureWindowsPath
ROOT=Path(__file__).resolve().parents[1]

def entries(root):
    known=set()
    with (root/'SHA256SUMS').open('r',encoding='utf8') as fp:
        for line in fp:
            sha,sep,name=line.rstrip('\r\n').partition('  ')
            if (not sep or not re.fullmatch(r'[a-f0-9]{64}',sha) or not name or
                name.casefold() in known or name.startswith('/') or ':' in name or
                '\\' in name or PureWindowsPath(name).drive or
                any(p in ('','.','..') for p in name.split('/'))):
                raise ValueError('Unexpected checksum line')
            known.add(name.casefold())
            yield root/PurePosixPath(name),sha
    if not {'release.json','tests/plan.json','bin/spiceinit.exe','bin/isis.dll'}<=known:
        raise ValueError('Incomplete checksum list')

def check(root):
    n=total=errors=0
    for path,want in entries(root):
        try:
            if path.is_symlink() or not path.resolve(strict=True).is_relative_to(root):
                raise ValueError('Unexpected file location')
            with path.open('rb') as stream:
                got=hashlib.file_digest(stream,'sha256').hexdigest()
            total+=path.stat().st_size
            if got!=want:raise ValueError('SHA-256 mismatch')
        except (OSError,ValueError) as e:
            print(path.relative_to(root),e,flush=True)
            errors+=1
        n+=1
        if n%500==0:print('Checked',n,'files,',round(total/2**30,2),'GiB',flush=True)
    print('FINISHED',n,'files,',total,'bytes,',errors,'errors',flush=True)
    return int(bool(errors))
if __name__=='__main__':sys.exit(check(ROOT))
