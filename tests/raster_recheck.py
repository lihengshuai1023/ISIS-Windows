"""Same-solver raster controls. Preserve complete ISIS files including camera tables."""
import csv,gzip,math,shutil
from package_identity import filehash
from science_review import require

def measure(path,folder,ref):
    import pixels
    result=pixels.check(path,folder,ref)
    # In addition to the standard absolute/relative tolerances, bound any
    # changed value to an adjacent stored float. Keep 1-based coordinates.
    if result['status'] in ('EXACT','FORMAT'):return result
    import numpy as np
    worst=0
    example=None
    with gzip.open(pixels.blob(folder,ref['sha256']),'rb') as src:
        for band,start,b in pixels.stream(path):
            a=np.frombuffer(src.read(b.nbytes),dtype=b.dtype).reshape(b.shape)
            changed=a!=b
            if not np.any(changed):continue
            x,y=a[changed],b[changed]
            if b.dtype!=np.dtype('<f4') or not np.all(np.isfinite(x)&np.isfinite(y)):
                result['uncomparable']=True
                continue
            def rank(v):
                u=v.view('<u4').astype(np.int64)
                return np.where(u>=2**31,2**31-u,u)
            distances=np.abs(rank(x)-rank(y))
            i=int(distances.argmax())
            if int(distances[i])>worst:
                worst=int(distances[i])
                line,col=divmod(int(np.flatnonzero(changed)[i]),b.shape[1])
                example=dict(band=band,line=start+line+1,sample=col+1,
                             linux=float(x[i]),actual=float(y[i]))
    result.update(max_ulp=worst,worst_pixel=example)
    return result

def capture(root,folder,refs,row,dest):
    from driver import below
    items=row['raster_recheck']={}
    archive=dest/'images'/row['id']
    archive.mkdir(parents=True,exist_ok=False)
    # Save all available files before doing any measurements, even if another
    # output failed, so a partial run can still be diagnosed.
    for name in refs:
        source=below(folder,name)
        if not source.is_file() or source.is_symlink():continue
        target=below(archive,name)
        target.parent.mkdir(exist_ok=True,parents=True)
        shutil.copyfile(source,target)
        items[name]=dict(cube=filehash(source))
    for name,item in items.items():
        item['pixels']=measure(below(archive,name),root/'validation/round8/pixels',refs[name])

def assess(key,refs,row,dest):
    from driver import below
    items=row['raster_recheck']
    require(set(items)==set(refs)==set(row['pixels']) and refs,'完整影像清单不符')
    total=changes=maximum=0
    for name,ref in refs.items():
        item=items[name]
        image=below(dest/'images'/key,name)
        require(image.is_file() and not image.is_symlink() and image.resolve().is_relative_to(dest.resolve())
                and filehash(image)==item['cube'],'留存影像缺失或校验不符 '+name)
        actual=item['pixels']
        require(all(actual[k]==row['pixels'][name][k] for k in ('sha256','types','samples'))
                and all(actual[k]==ref[k] for k in ('types','samples')),'原始测量与留存影像不符 '+name)
        total+=actual['samples']
        if actual['sha256']==ref['sha256']:
            require(actual==dict(ref,status='EXACT',over=0,different=0),'完全一致记录有误 '+name)
            continue
        require(actual['status']=='CLOSE' and not actual['over'] and not actual['special']
                and not actual.get('uncomparable') and actual['first'] is None
                and 0<actual['different']<=actual['samples'] and actual['max_ulp']==1
                and 0<actual['max_abs']<math.inf and ref['types']==['<f4'],
                '超差、特殊值变化或差异超过一个单精度间距 '+name)
        changes+=actual['different']
        maximum=max(maximum,actual['max_ulp'])
    return f'{len(refs)} 幅共 {total} 个像元，差异 {changes}，最大 {maximum} ULP，超差与特殊值变化均为 0'

def table(records,dest):
    rows=[r for r in records if r.get('raster_recheck')]
    if not rows:return
    with (dest/'raster-check.tsv').open('w',encoding='utf-8-sig',newline='') as f:
        out=csv.writer(f,delimiter='\t',lineterminator='\r\n')
        out.writerow(['用例','影像','同算法对照','总像元','差异','超差','特殊值变化','最大绝对差',
                      '最大ULP','波段','列','行','Linux','本次','整文件SHA256'])
        for row in rows:
            for name,item in row['raster_recheck'].items():
                p=item.get('pixels',{})
                xy=p.get('worst_pixel') or {}
                out.writerow([row['id'],name,p.get('status','ERROR'),
                    *(p.get(k,0 if p.get('status')=='EXACT' else '') for k in
                     ('samples','different','over','special','max_abs','max_ulp')),
                    *(xy.get(k,'') for k in ('band','sample','line','linux','actual')),item['cube']])
