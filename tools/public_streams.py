"""Freeze independently published generic ISIS cube streams for the portable diagnostics.

The original object identity and payload checksums are separate. A Linux
reference can share storage with a published product only if its complete,
uncompressed, typed sample stream matches. No diagnostic replaces a verdict.
"""
from layout import *
import sys,re,collections,shutil,tempfile,math
sys.path.insert(0,str(a/'tests'))
from inventory import signature
from package_identity import filehash
from public_control import links,read,readable_cube

base=build/'public-truth'
dest=build/'public-rasters'

def selected():
    db=read(base/'inventory.json')['files']
    return {k:v for k,v in db.items() if k.lower().endswith('.cub')}

def prepare():
    from osgeo import gdal
    from pixels import freeze
    from tracking import Tracking,is_tracking
    from checks import radiometry
    from replay import save
    gdal.UseExceptions()
    gdal.SetConfigOption('GDAL_PAM_ENABLED','NO')
    gdal.SetConfigOption('GDAL_DISABLE_READDIR_ON_OPEN','EMPTY_DIR')
    index=selected()
    plan=read(out/'tests/plan.json')
    files=links(plan)
    result={}
    tokens=0
    for j,(key,info)in enumerate(sorted(index.items()),1):
        (c,name),=files[key]
        if name not in c.get('pixels',{}):raise ValueError('Not a measured raster '+key)
        source=base/'cache'/info['etag']
        if (not re.fullmatch(r'[a-f0-9]{32}(?:-\d+)?',info['etag']) or source.is_symlink()
            or filehash(source)!=info['sha256'] or source.stat().st_size!=info['bytes']):
            raise ValueError('Published source does not match '+key)
        with tempfile.TemporaryDirectory(dir=base,prefix='read-')as d:
            path=Path(d)/Path(key).name
            legacy=readable_cube(source,path)
            tokens+=bool(legacy)
            if is_tracking(path):
                unit=Tracking(path)
                shape=[unit.nx,unit.ny,1]
                gt=unit.transform
            else:
                ds=gdal.OpenEx(str(path),gdal.OF_RASTER,allowed_drivers=['ISIS2','ISIS3'])
                shape=[ds.RasterXSize,ds.RasterYSize,ds.RasterCount]
                gt=ds.GetGeoTransform(can_return_null=True)
                ds=None
            stream=freeze(path,dest/'pixels')
            entry=dict(source=key,file_sha256=info['sha256'],pixels=stream,
                       geometry=dict(shape=shape,transform=list(gt)if gt is not None else None),
                       radiometry=radiometry(path))
            if legacy:entry['legacy_label']=legacy
            group=result.setdefault(c['id'],{})
            if name in group:raise ValueError('Duplicate product '+name)
            group[name]=entry
        if j%50==0 or j==len(index):print('Public cubes',j,len(index),'legacy PVL',tokens,flush=True)
    plan['published']=result
    validated=audit(plan)
    save(dest/'products.json',dict(products=result,inventory=filehash(base/'inventory.json'),summary=validated))
    old={v['sha256']for c in plan['cases'] for v in c.get('pixels',{}).values()}
    new=refs(plan)-old
    print(validated,'additional streams',len(new),'bytes',sum((dest/'pixels'/tag[:2]/(tag+'.gz')).stat().st_size for tag in new))

def refs(plan):
    return {item['pixels']['sha256']for products in plan.get('published',{}).values()for item in products.values()}

def audit(plan):
    names=links(plan)
    by_source=selected()
    checked=set()
    count=legacy=samples=0
    for key,products in plan['published'].items():
        if not products:raise ValueError('Missing products '+key)
        for name,data in products.items():
            source=data['source']
            (c,path),=names[source]
            raw=data['pixels']
            shape=data['geometry']['shape']
            if (source in checked or c['id']!=key or path!=name or name not in c['pixels']
                or data['file_sha256']!=by_source[source]['sha256'] or not re.fullmatch(r'[0-9a-f]{64}',raw['sha256'])
                or len(shape)!=3 or math.prod(shape)!=raw['samples'] or shape[2]!=len(raw['types'])
                or data['radiometry']['bands'][-1]['end']!=shape[2]):raise ValueError('Bad published product '+source)
            checked.add(source)
            legacy+=int('legacy_label'in data)
            count+=1
            samples+=raw['samples']
    if checked!=by_source.keys() or len(checked)!=620 or legacy!=50:raise ValueError('Incomplete truth inventory')
    return dict(images=count,workflows=len(plan['published']),samples=samples,legacy_headers=legacy,
                unique_samples=len(refs(plan)),inventory_sha256=filehash(base/'inventory.json'),
                index_sha256=signature(plan['published']))

def link(plan):
    data=read(dest/'products.json')
    if data['inventory']!=filehash(base/'inventory.json'):raise ValueError('Stale published products')
    plan['published']=data['products']
    if audit(plan)!=data['summary']:raise ValueError('Published inventory changed')
    return plan

if __name__=='__main__':prepare()
