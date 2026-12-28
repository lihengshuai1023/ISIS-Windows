"""Package upstream notices from the actual inputs used on the reference build host."""
from layout import *
import argparse,hashlib,re,zipfile
from export_sources import Bundle
def assemble(dest):
    data=Bundle(dest)
    for name in ('LICENSE.md','AUTHORS.rst','CHANGELOG.md','DISCLAIMER.md'):
        data.file(src.parent/name,'ISIS/'+name)
    for name in ('ale','btree','csm','filesystem','spiceql','usgscsm','googletest-1.16.0','nn/nn'):
        for f in sorted((dep/name).iterdir()):
            if f.name.startswith(('LICENSE','NOTICE','DISCLAIMER','COPYING')) and f.is_file():
                data.file(f,'sources/'+name+'/'+f.name)
    for name in ('triangle.c','triangle.o'):
        file=build/'nn'/name
        if name=='triangle.c' and b'Modified for this ISIS Win64 port' not in file.read_bytes():
            raise ValueError('Refresh the adapted Triangle source and object')
        data.file(file,'sources/nn/'+name)
    data.file(dep/'nn/nn/triangle.h','sources/nn/triangle.h')
    data.file(build/'nn/config.h','sources/nn/config.h')
    for part in ('NAIF.txt','LGPL-3.txt','GPL-3.txt','CC0-1.0.txt','GCC-Runtime-Exception.txt','Apache-2.0.txt','TNT.txt'):
        data.file(vendor.parent/'licenses'/part,'licenses/'+part)
    data.tree(a/'third_party/angles','sources/isisangles')
    data.tree(ucrt/'share/licenses','MSYS2/ucrt64')
    data.tree(dep/'opencv4/ucrt64/share/licenses','MSYS2/opencv4')
    data.tree(out/'share/licenses','resources')
    for name in ('clang-21','libclang-common-21-dev','lld-21','binutils-mingw-w64-x86-64','ninja-build'):
        source=host/'share/doc'/name/'copyright'
        if name=='binutils-mingw-w64-x86-64' and not source.is_file():
            source=build/'compiler-notices/usr/share/doc/binutils-mingw-w64-base/copyright'
        data.file(source,'build-tools/'+name+'/copyright')
    index={}
    for name in ('eigen','jama','tnt','highfive','nanoflann','spiceql','ale','usgscsm','spiceypy','plio',
                 'jinja2','markupsafe','affine','kalasiris','pvl','pyyaml'):
        record,=(linux/'conda-meta').glob(name+'-[0-9]*.json')
        obj=json.loads(record.read_bytes())
        index[name]={k:obj.get(k) for k in ('name','version','build','sha256','license')}
        notices=Path(obj['link']['source'])/'info/licenses'
        if notices.is_dir():data.tree(notices,'reference-packages/'+name)
    data.add('reference-packages/versions.json',(json.dumps(index,indent=1)+'\n').encode())
    data.file(a/'packages.lock.json','MSYS2/packages.lock.json')
    data.write()
if __name__=='__main__':
    p=argparse.ArgumentParser()
    p.add_argument('archive',type=Path)
    assemble(p.parse_args().archive)
