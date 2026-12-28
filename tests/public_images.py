"""Compare native outputs directly with published generic ISIS test images.

Secondary diagnostics only. The reference package and its one-to-one file
mapping are frozen in plan.json. Never treat two distinct image hashes as
equivalent just because each is close to a different Linux result.
"""
from comparison import compare
from inventory import pixel_consistency
import collections

def metadata(ref,item):
    geometry=ref['geometry']
    raster=item.get('raster',{})
    return dict(shape=geometry['shape']==raster.get('shape'),
                geotransform=not compare({'raster':geometry['transform']},{'raster':raster.get('geotransform')})[1],
                radiometry=not compare({'radiometry':ref['radiometry']},{'radiometry':item.get('radiometry')})[1])

def evaluate(case,record,products,folder,blobs,env,log):
    from driver import below
    from pixels import check
    answers={}
    for name,product in products.items():
        image=record['observed']['files'].get(name,{})
        refs=product['pixels']
        profile=metadata(product,image)
        linux=case['pixels'][name]
        primary=record['pixels'][name]
        if not profile['shape']:
            bits=dict(status='FORMAT',samples=0)
        elif primary.get('sha256')==refs['sha256'] and all(primary.get(k)==refs[k]for k in ('types','samples')):
            bits=dict(**refs,status='EXACT',different=0,over=0)
        elif linux==refs and primary['status']!='FORMAT':
            bits=dict(primary)
        else:
            mapping=case['reference']['files'][name].get('encoding') if profile['radiometry'] else None
            bits=check(below(folder,name),blobs,refs,mapping)
        answers[name]=dict(metadata=profile,pixels=bits)
    import zipfile
    from public_cube import compare_file
    with zipfile.ZipFile(blobs.parent/'published-cubes.zip')as archive:
        for name,ref in products.items():
            measured=answers[name]
            measured['cubediff']=compare_file(folder,env,log,archive,ref,name,blobs,measured['metadata']['shape'])
    record['published']=answers
    validate(case,record,products)

def validate(case,record,products):
    found=record.get('published',{})
    if found.keys()!=products.keys():raise ValueError('Published image count differs')
    if not products:return
    for name,ref in products.items():
        target=ref['pixels']
        result=found[name]
        observed=record['observed']['files'].get(name,{})
        profile=metadata(ref,observed)
        if profile!=result['metadata']:raise ValueError('Published raster metadata mismatch')
        other=result['pixels']
        primary=record['pixels'][name]
        if 'tolerance'in ref:
            from public_cube import validate as verify_cube
            verify_cube(ref,result['cubediff'],profile['shape'])
        if primary.get('sha256') and other.get('sha256') and any(
                primary.get(k)!=other.get(k) for k in ('sha256','samples','types')):
            raise ValueError('Published comparison used a different output')
        if not profile['shape'] and other['status']!='FORMAT':raise ValueError('Changed raster shape')
        if other['status']=='FORMAT':
            if (profile['shape'] and primary.get('types')==target['types'] and primary.get('samples')==target['samples']):
                raise ValueError('Spurious format mismatch')
        else:
            pixel_consistency({name:target},{name:other})
        if (profile['shape'] and target==case['pixels'][name] and
                primary['status']!='FORMAT' and any(primary.get(k)!=other.get(k)
                    for k in ('status','different','over','sha256','samples','types'))):
            raise ValueError('Inconsistent measurement for the same reference')

def summary(records):
    counts=collections.Counter()
    cube=collections.Counter()
    samples=over=metadata_differences=0
    for r in records:
        for product in r.get('published',{}).values():
            val=product['pixels']
            if 'cubediff'in product:cube[product['cubediff']['status']]+=1
            counts[val['status']]+=1
            metadata_differences+=int(not all(product['metadata'].values()))
            if val['status']!='FORMAT':
                samples+=val['samples']
                over+=val['over']
    return dict(counts=dict(counts),cubediff=dict(cube),images=sum(counts.values()),samples=samples,over=over,
                metadata_differences=metadata_differences)

def table(plan,records):
    import csv,io
    results={row['id']:row for row in records}
    text=io.StringIO(newline='')
    writer=csv.writer(text,delimiter='\t',lineterminator='\r\n')
    writer.writerow(['测试编号','Windows 产物','Linux 对照','USGS 公开对照','尺寸','仿射变换','波段标定',
                     '可比像元','超差像元','最大有效像元绝对差','cubediff 对照','DN 绝对容差','容差来源',
                     '有效像元超差','特殊像元差异','最大超差 DN','cubediff 退出码','公开来源','公开文件 SHA-256'])
    for key,images in sorted(plan['published'].items()):
        record=results.get(key,{})
        for name,ref in sorted(images.items()):
            row=record.get('published',{}).get(name,{})
            detail=row.get('pixels',{})
            fields=row.get('metadata',{})
            cube=row.get('cubediff',{})
            limit=ref.get('tolerance',{})
            def signal(k):return ('一致' if fields[k]else '有差异') if k in fields else ''
            writer.writerow([key,name,record.get('pixels',{}).get(name,{}).get('status','NOT_RUN'),
                detail.get('status','NOT_RUN'),signal('shape'),signal('geotransform'),signal('radiometry'),
                detail.get('samples','') if detail.get('status')!='FORMAT'else '',
                detail.get('over',''),detail.get('max_abs',''),cube.get('status','NOT_RUN'),limit.get('value',''),
                ('Makefile' if limit.get('makefile')else 'default')if limit else '',cube.get('valid',''),
                cube.get('special',''),cube.get('max_dn',''),cube.get('exit',''),ref['source'],ref['file_sha256']])
    stats=summary(results.values())
    stats['available']=sum(map(len,plan['published'].values()))
    return stats,text.getvalue().encode('utf-8-sig')

def save(dest,plan,records):
    stats,content=table(plan,records)
    (dest/'published.tsv').write_bytes(content)
    return stats

def check(dest,plan,records,reported):
    if not plan.get('published'):return reported is None
    stats,content=table(plan,records)
    path=dest/'published.tsv'
    return (reported==stats and path.is_file() and path.stat().st_size==len(content)
            and path.read_bytes()==content)
