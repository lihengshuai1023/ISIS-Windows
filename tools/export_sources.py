"""Assemble the local build inputs without bundling build-host accounts, caches or outputs."""
from layout import *
from frozen import inputs,checksum
import sources,bootstrap,upstream_cpp
import argparse,zipfile,hashlib,os,re
from pathlib import PurePosixPath

class Bundle:
    def __init__(self,dest):
        self.dest=dest
        self.files={}
    def file(self,path,name,expected=None):
        if not path.is_file():raise FileNotFoundError(path)
        if expected is not None and checksum(path)!=expected:raise ValueError(path)
        self.add(name,path)
    def add(self,name,item):
        if name in self.files or name.startswith('/') or '..' in name.split('/') or '\\' in name:raise ValueError(name)
        self.files[name]=item
    def tree(self,path,name,skip=()):
        if not path.is_dir():raise FileNotFoundError(path)
        for f in sorted(path.rglob('*')):
            rel=f.relative_to(path)
            if not f.is_file() or any(k in {*skip,'__pycache__','.git','.pytest_cache'} for k in rel.parts):continue
            if f.suffix in ('.pyc','.pyo','.pdb','.so','.a','.dll','.exe','.o','.pyd'):continue
            self.file(f,name+'/'+rel.as_posix())
    def write(self):
        self.dest.parent.mkdir(exist_ok=True,parents=True)
        temp=self.dest.with_suffix('.writing')
        manifest={}
        with zipfile.ZipFile(temp,'w',allowZip64=True) as z:
            for n,item in sorted(self.files.items()):
                stored=n.endswith(('.tar.gz','.zst','.deb'))
                if stored:
                    z.write(item,n)
                    manifest[n]=checksum(item)
                else:
                    data=item.read_bytes() if isinstance(item,Path) else item
                    if (str(Path.home())+'/').encode() in data:raise ValueError('Build path in '+n)
                    z.writestr(n,data,compress_type=zipfile.ZIP_DEFLATED,compresslevel=3)
                    manifest[n]=hashlib.sha256(data).hexdigest()
            z.writestr('manifest.json',json.dumps(manifest,indent=1,sort_keys=True)+'\n')
        with zipfile.ZipFile(temp) as z:
            for n,sha in manifest.items():
                with z.open(n) as f:
                    if hashlib.file_digest(f,'sha256').hexdigest()!=sha:raise ValueError(n)
        os.replace(temp,self.dest)
        print(self.dest.name,len(self.files),'files',self.dest.stat().st_size,checksum(self.dest),flush=True)

def codegen(bundle):
    catalog={}
    def item(p,depends):
        key=p.relative_to(w).as_posix()
        catalog[key]=dict(files=inputs(depends),sha256=checksum(p))
        bundle.file(p,'generated/'+key)
    for p in (build/'moc').rglob('moc_*.cpp'):
        h=build/'stage'/p.relative_to(build/'moc').parent/(p.stem[4:]+'.h')
        item(p,[h])
    for f in json.loads((build/'inventory.json').read_bytes())['forms']:
        path,=list(src.glob('src/*/objs/*/'+f))+list(src.glob('src/*/apps/*/'+f))
        item(build/'gen'/('ui_'+path.stem+'.h'),[path])
    protos=sorted((src/'src/control/objs/ControlNetVersioner').glob('*.proto'))
    for p in protos:
        for ext in ['.pb.h','.pb.cc']:item(build/'gen'/(p.stem+ext),protos)
    for name,folder in [('astroset',src/'python_bindings'),('isiscore',src/'src/core/swig'),
                        ('pyspiceql',dep/'spiceql/bindings/python')]:
        from python_types import dependencies
        files=dependencies(name,folder)
        item(build/'gen'/(name+'_wrap.cxx'),files)
        item(out/'lib/python3.14/site-packages'/name/(name+'.py'),files)
    if len(catalog)!=347:raise ValueError(('Wrong generated file inventory',len(catalog)))
    bundle.add('generated/index.json',(json.dumps(catalog,indent=1,sort_keys=True)+'\n').encode())

def export_sdk(dest):
    if out!=w/'install':raise ValueError('Export from build host')
    bundle=Bundle(dest)
    archives=previous/'packages'
    bundle.file(archives/'isis-asp.tar.gz','archives/isis-asp.tar.gz',bootstrap.isis_sha)
    for name,value in json.loads((a/'packages.lock.json').read_bytes()).items():
        bundle.file(w/'net'/name,'archives/'+name,value['sha256'])
    for name,(project,rev,digest) in sources.sources.items():
        file=f'{name}-{rev}.tar.gz'
        bundle.file(w/'net'/file,'archives/'+file,digest)
    bundle.file(w/'net'/upstream_cpp.archive,'archives/'+upstream_cpp.archive,upstream_cpp.sha)
    for name in ['clang-21','libclang-common-21-dev','lld-21','binutils-mingw-w64-x86-64','ninja-build']:
        deb,=archives.glob(name+'_*.deb')
        bundle.file(deb,'host-debs/'+deb.name)
    bundle.tree(vendor/'cspice','vendor/cspice')
    bundle.file(vendor.parent/'licenses/NAIF.txt','vendor/NAIF.txt')
    for name in ['tnt','jama','highfive','eigen3']:
        bundle.tree(linux/'include'/name,'headers/include/'+name)
    for name in ['include/nanoflann.hpp','isis_version.txt','ale_version.txt']:bundle.file(linux/name,'headers/'+name)
    pure=linux/'lib/python3.13/site-packages'
    for name in ['pvl','spiceypy','yaml','jinja2','markupsafe','affine','plio','kalasiris']:
        bundle.tree(pure/name,'headers/lib/python3.13/site-packages/'+name,{'test','tests'})
    for name in ('pvl','spiceypy','ale','pyspiceql','pyyaml','jinja2','markupsafe','plio','kalasiris','affine'):
        meta,=pure.glob(name+'-*.dist-info')
        bundle.tree(meta,'headers/lib/python3.13/site-packages/'+meta.name,{'RECORD','direct_url.json','INSTALLER'})
    for name in ('fonts/NotoSans-Regular.ttf','licenses/fonts-noto-core/copyright'):
        bundle.file(out/'share'/name,'headers/share/'+name)
    codegen(bundle)
    bundle.write()

def export_port(dest):
    b=Bundle(dest)
    b.tree(a,'isis-full-windows')
    b.write()
if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('destination',type=Path)
    p.add_argument('--port',action='store_true')
    args=p.parse_args()
    (export_port if args.port else export_sdk)(args.destination)
