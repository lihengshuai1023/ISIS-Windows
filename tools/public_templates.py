"""Preserve original headers and ancillary blobs for real ISIS cubediff.

Published .cub pixel bytes already reside in the shared validation store.
Retain only the remaining structure. Prove byte identity on every image.
"""
from layout import *
import re,sys,zipfile,math,collections
sys.path.insert(0,str(a/'tests'))
from public_streams import base,dest,selected,read,filehash
from public_cube import pixels_into,reconstruct
from replay import save

path=dest/'published-cubes.zip'

def tolerance(key):
    unit,leaf=key.split('/truth/',1)
    if not unit.startswith('isis/src/')or not leaf.endswith('.cub'):raise ValueError('Invalid source')
    file=src.parent/unit/'Makefile'
    lines=[line.split('#',1)[0].strip()for line in file.read_text().splitlines()]
    explicit=[]
    for line in lines:
        m=re.fullmatch(re.escape(leaf)+r'\.TOLERANCE\s*=\s*(\S+)',line)
        if m:explicit.append(m[1])
        elif line.startswith(leaf+'.TOLERANCE')or line.startswith(leaf+'.IGNORESPECIAL'):
            raise ValueError('Review directive '+line)
    # Both fx examples repeat a simple unconditioned '=' assignment.
    # As in GNU Make, the last assignment supplies the effective value.
    if len(explicit)>1 and key not in (
            'isis/src/base/apps/fx/tsts/bandDependent/truth/inaTruth.cub',
            'isis/src/base/apps/fx/tsts/camera/truth/ina.cub'):raise ValueError('Duplicate tolerance '+key)
    value=explicit[-1]if explicit else '1e-8'
    if not re.fullmatch(r'[\d.]+(?:[eE][+-]?\d+)?',value) or not 0<=float(value)<1e6:raise ValueError(value)
    return dict(value=value,makefile=bool(explicit),assignments=explicit)

def prepare():
    from osgeo import gdal
    gdal.UseExceptions()
    if not re.search(r'(?m)^[ \t]*TOLERANCESTR=1e-8$',(src/'scripts/compare_test_files.sh').read_text()):
        raise ValueError('Review upstream default')
    original=read(dest/'products.json')
    items=original['products']
    source=selected()
    unique=set()
    temp=path.with_suffix('.writing')
    with zipfile.ZipFile(temp,'w',compression=zipfile.ZIP_DEFLATED,compresslevel=4)as outzip:
        for group in items.values():
            for ref in group.values():
                key=ref['source']
                if ref['file_sha256']in unique:continue
                item=source[key]
                file=base/'cache'/item['etag']
                if filehash(file)!=ref['file_sha256']:raise ValueError('Original changed')
                buf=bytearray(file.read_bytes())
                pixels_into(buf,ref,None)
                meta=zipfile.ZipInfo(ref['file_sha256']+'.template',(2000,1,1,0,0,0))
                outzip.writestr(meta,buf,compress_type=zipfile.ZIP_DEFLATED,compresslevel=4)
                unique.add(ref['file_sha256'])
                if len(unique)%100==0:print('Templates',len(unique),flush=True)
    count=explicit=0
    with zipfile.ZipFile(temp)as bundle:
        for group in items.values():
            for ref in group.values():
                key=ref['source']
                try:
                    reconstruct(bundle,ref,dest/'pixels')
                except Exception:
                    print('Review',key,flush=True)
                    raise
                count+=1
                explicit+=int(tolerance(key)['makefile'])
                if count%100==0:print('Verified whole cubes',count,flush=True)
    if count!=620:raise ValueError('Expected 620 reference cubes')
    os.replace(temp,path)
    info=dict(archive_sha256=filehash(path),archive_bytes=path.stat().st_size,unique=len(unique),
        images=count,makefile=explicit,default=count-explicit,tool=filehash(Path(__file__)),
        library=filehash(a/'tests/public_cube.py'),products=filehash(dest/'products.json'),
        compare_test_files=filehash(src/'scripts/compare_test_files.sh'))
    save(dest/'templates.json',info)
    print(info)

def attach(plan,root):
    import shutil
    data=read(dest/'templates.json')
    if (data['tool']!=filehash(Path(__file__)) or data['library']!=filehash(a/'tests/public_cube.py')
        or data['products']!=filehash(dest/'products.json') or data['archive_sha256']!=filehash(path)
        or data['compare_test_files']!=filehash(src/'scripts/compare_test_files.sh')):raise ValueError('Stale cube templates')
    for group in plan['published'].values():
        for entry in group.values():entry['tolerance']=tolerance(entry['source'])
    shutil.copy2(path,root/'validation'/path.name)
    plan['public_cubes']=data
    audit(plan,root)

def audit(plan,root):
    data=plan['public_cubes']
    file=root/'validation'/path.name
    if data['archive_sha256']!=filehash(file) or data['library']!=filehash(root/'tests/public_cube.py'):
        raise ValueError('Different template or decoder')
    entries=[entry for group in plan['published'].values()for entry in group.values()]
    if any(entry['tolerance']!=tolerance(entry['source'])for entry in entries):raise ValueError('Different cubediff tolerance')
    if len(entries)!=data['images'] or sum(e['tolerance']['makefile'] for e in entries)!=data['makefile']:
        raise ValueError('Invalid published comparison count')
    with zipfile.ZipFile(file)as bundle:
        keys={e['file_sha256']+'.template' for e in entries}
        if len(bundle.namelist())!=data['unique'] or set(bundle.namelist())!=keys:raise ValueError('Template list mismatch')

if __name__=='__main__':prepare()
