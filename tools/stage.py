"""Prepare isolated, reproducible build copies of all source units selected by ISIS."""
from layout import *
from patches import patch
from collections import defaultdict,Counter
import concurrent.futures,hashlib,re,shutil,subprocess
stage=build/'stage'
inc=build/'inc'
gen=build/'gen'
mocs=build/'moc'
qt=linux/'lib/qt6'
for p in (stage,inc,gen,mocs,out/'bin/xml'):p.mkdir(parents=True,exist_ok=True)
def update(file,body):
    if isinstance(body,str):body=body.encode()
    if file.is_file() and file.read_bytes()==body:return False
    file.parent.mkdir(exist_ok=True,parents=True)
    file.write_bytes(body)
    return True
def sym(file,target):
    if file.is_symlink() and file.resolve()==target.resolve():return
    if file.exists():raise ValueError(file)
    file.symlink_to(target,target_is_directory=target.is_dir())

def stage_all():
    checked_in=os.environ.get('ISIS_USE_CHECKED_IN')=='1'
    if checked_in:print('Using checked-in C++ units from',a/'windows-src',flush=True)
    dirs=[d for folder in ('apps','objs') for d in sorted((src/'src').glob('*/'+folder+'/*')) if d.is_dir()]
    dirs+=[src/'src/core/src',src/'src/core/include',src.parent/'SensorUtilities/src',src.parent/'SensorUtilities/include']
    plugins=defaultdict(list)
    apps={}
    headers=[]
    mheaders=[]
    forms=[]
    cpp=[]
    modified=[]
    pin={}
    for d in dirs:
        key=d.relative_to(src.parent)
        if (d/'main.cpp').exists():
            assert d.parent.name=='apps',d
            assert d.name not in apps
            xml=d/(d.name+'.xml')
            assert xml.is_file(),d
            update(out/'bin/xml'/xml.name,xml.read_bytes())
            apps[d.name]={"module":d.parent.parent.name,"path":str(key),'source_sha256':hashlib.sha256((d/'main.cpp').read_bytes()).hexdigest(),'xml_sha256':hashlib.sha256(xml.read_bytes()).hexdigest()}
        for f in sorted(d.iterdir()):
            if f.is_dir() or f.name=='unitTest.cpp' or f.suffix not in ('.c','.cpp','.h','.hh','.hpp','.plugin','.ui'):continue
            rel=key/f.name
            raw=f.read_bytes()
            pin[str(rel)]=hashlib.sha256(raw).hexdigest()
            if f.suffix=='.plugin':
                plugins[f.name].append(raw.strip()+b'\n')
                continue
            if f.suffix=='.ui':
                forms.append(f)
                continue
            text=raw.decode('utf-8','surrogateescape')
            if checked_in:
                # Already adapted: never apply Windows edits a second time.
                edited=(a/'windows-src'/rel).read_bytes().decode('utf-8','surrogateescape')
            else:
                edited=patch(str(rel),text)
            if text!=edited:modified.append(str(rel))
            dest=stage/rel
            update(dest,edited.encode('utf-8','surrogateescape'))
            if f.suffix in ('.h','.hh','.hpp'):
                headers.append(dest)
                if 'Q_OBJECT' in edited:mheaders.append(dest)
                if not (inc/f.name).exists():sym(inc/f.name,dest)
            else:cpp.append(str(dest.relative_to(w)))
    for dir_ in ['jama','highfive','nanoflann.hpp']:sym(inc/dir_,linux/'include'/dir_)
    # TNT's inline sparse-matrix constructor is ill-formed when parsed by clang.
    # Copy const inputs to owning arrays. Do not alter the Linux installation.
    for file in (linux/'include/tnt').glob('*.h'):
        data=file.read_bytes()
        if file.name=='tnt_sparse_matrix_csr.h':
            data=re.sub(br'val_\(nz,val\),\s+rowptr_\(M, r\), colind_\(nz, c\), dim1_\(M\), dim2_\(N\) \{\}',
              b'''val_(nz), rowptr_(M+1), colind_(nz), dim1_(M), dim2_(N) {
              for(int i=0;i<nz;++i) {val_[i]=val[i];colind_[i]=c[i];}
              for(int i=0;i<=M;++i) rowptr_[i]=r[i];
          }''',data)
        update(build/'compat/tnt'/file.name,data)
    link=inc/'tnt'
    if link.is_symlink() and link.resolve()==(linux/'include/tnt').resolve():
        temp=inc/'tnt-adapted'
        temp.symlink_to(build/'compat/tnt',target_is_directory=True)
        temp.replace(link)
    sym(link,build/'compat/tnt')
    for k,items in plugins.items():
        update(out/'lib'/k,b'\n'.join(items))
    for k in ['IsisPreferences','TestPreferences']:
        update(out/k,(src/k).read_bytes())
    update(out/'isis_version.txt',(linux/'isis_version.txt').read_bytes())
    update(out/'ale_version.txt',(linux/'ale_version.txt').read_bytes())
    for f in (src/'appdata').rglob('*'):
        if f.is_file():update(out/f.relative_to(src),f.read_bytes())
    # Replicate the extra installation targets in upstream CMakeLists.txt.
    for pattern in ['appdata/serialnumbers/*.trn',*['src/*/apps/*/*.'+s for s in ('typ','trn','pft','def')]]:
        for f in sorted(src.glob(pattern)):update(out/'appdata/translations'/f.name,f.read_bytes())
    for f in sorted(src.glob('src/*/templates/*.def')):update(out/'appdata/templates/apollo'/f.name,f.read_bytes())
    import frozen
    def moc(h):
        dest=mocs/h.relative_to(stage).parent/('moc_'+h.stem+'.cpp')
        if frozen.apply(dest,[h]):return str(dest.relative_to(w))
        if not dest.is_file() or dest.stat().st_mtime_ns < h.stat().st_mtime_ns:
            dest.parent.mkdir(parents=True,exist_ok=True)
            result=subprocess.run([qt/'moc','-DQ_OS_WIN','-D_WIN32','-I'+str(inc),h,'-o',dest],capture_output=True)
            if result.returncode:raise RuntimeError((h,result.stderr.decode()[:500]))
        return str(dest.relative_to(w))
    for f in forms:
        dest=gen/('ui_'+f.stem+'.h')
        if frozen.apply(dest,[f]):continue
        if not dest.is_file() or dest.stat().st_mtime_ns<f.stat().st_mtime_ns:subprocess.run([qt/'uic',f,'-o',dest],check=True)
    with concurrent.futures.ThreadPoolExecutor(6) as pool:qtfiles=list(pool.map(moc,mheaders))
    info={'apps':apps,'cpp':cpp,'moc':qtfiles,'forms':[f.name for f in forms],
          'plugins':{k:len(v) for k,v in plugins.items()},'modified':modified,'pinned':pin}
    update(build/'inventory.json',json.dumps(info,sort_keys=True,indent=2)+'\n')
    print("Apps",len(apps),"CPP",len(cpp),"Headers",len(headers),"Plugins",sum(info['plugins'].values()),"Forms",len(forms),"Moc",len(qtfiles),"Adapted",len(modified))
if __name__=='__main__':stage_all()
