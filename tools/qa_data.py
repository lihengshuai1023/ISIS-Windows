"""Freeze only public files from the ISIS upstream test tree and the NAIF conversions."""
from layout import *
from stage import update
import zipfile,hashlib,re,subprocess
def package():
    d=build/'gtest'
    root=d/'fixtures'
    canonical=src/'tests/data'
    sha=lambda f:hashlib.sha256(f.read_bytes()).hexdigest()
    files={};converted={}
    origin=sorted(f for f in canonical.rglob('*') if f.is_file() and f.name!='make_isisdata_mockup.sh')
    for f in origin:
        name='data/'+f.relative_to(canonical).as_posix()
        fixture=root/name
        if f.is_symlink() or fixture.is_symlink() or sha(f)!=sha(fixture):raise ValueError(name)
        files[name]=sha(f)
        if f.suffix in ('.xc','.xsp'):
            binary=fixture.with_suffix(f.suffix.replace('x','b'))
            if binary.is_symlink() or not binary.read_bytes().startswith(b'DAF/'):raise ValueError(binary)
            generated=binary.relative_to(root).as_posix()
            converted[generated]=name
            files[generated]=sha(binary)
    if len(files)!=727 or len(converted)!=18 or len({f.casefold() for f in files})!=len(files):raise ValueError('Wrong test corpus')
    temp=d/'cpp-data.writing'
    with zipfile.ZipFile(temp,'w',compression=zipfile.ZIP_DEFLATED,compresslevel=1) as z:
        for name in sorted(files):
            stamp=zipfile.ZipInfo(name)
            stamp.compress_type=zipfile.ZIP_DEFLATED
            z.writestr(stamp,(root/name).read_bytes(),compresslevel=1)
    with zipfile.ZipFile(temp) as z:
        for name,expected in files.items():
            if hashlib.sha256(z.read(name)).hexdigest()!=expected:raise ValueError(name)
    dest=d/'cpp-data.zip'
    temp.replace(dest)
    update(d/'cpp-data.json',json.dumps(dict(archive_sha256=sha(dest),sources=files,
        converted=converted,converter='NAIF tobin',excluded=['data/isisdata/make_isisdata_mockup.sh']),indent=1)+'\n')
    print('Verified',len(files),'files',dest.stat().st_size,'bytes',flush=True)
if __name__=='__main__':package()
