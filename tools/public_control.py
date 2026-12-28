"""Supplementary comparison with the public, generic ISIS application truth tree.

Match the original test directory and product name, never by apparent output
similarity. This does not imply an identical kernel archive, command flags,
hardware or shell postprocessing. No verdict in the native suite is changed.
"""
import argparse,collections,csv,hashlib,io,json,math,os,re,sys,tempfile
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'tests'))
from inventory import readplan
from package_identity import filehash
from comparison import compare

def read(path):return json.loads(path.read_bytes())
def links(plan):
    result=collections.defaultdict(list)
    for c in plan['cases']:
        parent=c.get('source')
        if not parent:continue
        for path in c.get('reference',{}).get('files',{}):
            if path.startswith('output/'):
                result[parent+'/truth/'+path[7:]].append((c,path))
            elif '/' not in path:
                result[parent+'/truth/'+path].append((c,path))
    return result

def registration(file):
    with file.open(encoding='utf-8-sig',newline='')as f:
        lines=csv.reader(f)
        if next(lines)!=['J2000Q0','J2000Q1','J2000Q2','J2000Q3','ET']:raise ValueError('Unexpected CK table columns')
        points=[[float(x)for x in row] for row in lines if row]
    if (not points or any(len(q)!=5 or not all(math.isfinite(v) for v in q)
        or abs(sum(t*t for t in q[:4])-1)>1e-9 for q in points)
        or any(a[4]>=b[4] for a,b in zip(points,points[1:]))):
        raise ValueError('Invalid pointing table')
    return dict(epochs=[r[4]for r in points],quaternions=[r[:4]for r in points])

def rotation(one,two):
    # Shortest unit-quaternion arc, converted to a 3D rotation angle.
    # Compare opposite signs as representations of the same attitude.
    def normalized(q):
        norm=math.hypot(*q)
        if len(q)!=4 or not math.isfinite(norm) or abs(norm-1)>1e-9:raise ValueError('Not a unit quaternion')
        return [v/norm for v in q]
    a=normalized(one)
    b=normalized(two)
    small,big=sorted((math.dist(a,b),math.dist(a,[-x for x in b])))
    return math.degrees(4*math.atan2(small,big))*3600

def angles(a,b):
    n=len(a['epochs'])
    if not n or any(len(v)!=n for v in (b['epochs'],a['quaternions'],b['quaternions'])):
        return {'status':'LENGTH'}
    dt=max(abs(x-y)for x,y in zip(a['epochs'],b['epochs']))
    q=list(zip(a['quaternions'],b['quaternions']))
    comp=max(abs(x-y)for v,w in q for x,y in zip(v,w))
    distances=[rotation(x,y)for x,y in q]
    return dict(status='COMPARED',states=n,max_epoch_seconds=dt,max_component=comp,
                raw_max_abs=max(dt,comp),max_arcseconds=max(distances),
                rms_arcseconds=math.sqrt(math.fsum(v*v for v in distances)/n))

def keys_without_measurement(record):
    return not (set(record)-{'written','format'})

def subset(file,expected,entry):
    import checks
    obj=checks.inspect_file(file)
    if 'pointing'in expected and file.name=='cktable.csv':
        obj['pointing']=registration(file)
    if keys_without_measurement(expected):return None
    allowed={'numbers','labels','content','size','pointing','rows','csv'}
    keep=set(obj)&allowed
    if not keep:return None
    # No substring selection or reordering inside a field. A different set of
    # named observations remains visible as a schema difference.
    if keep!=set(expected)&allowed:
        entry.update(expected_fields=sorted(set(expected)&allowed),public_fields=sorted(keep))
        return None
    return {k:obj[k]for k in sorted(keep)}

def measure_text(public,actual):
    if not actual:return dict(result='NO_RESULT')
    fields={k:actual[k]for k in public if k in actual}
    n,diff=compare(public,fields)
    _,reverse=compare(fields,public)
    result={'result':'FIELDS_DIFFER' if diff or reverse else 'FIELDS_MATCH','checks':n}
    sample=(diff or reverse)
    if sample:result['first_field']=sample[0]['key']
    if 'pointing'in public and 'pointing'in actual:result['pointing']=angles(public['pointing'],actual['pointing'])
    if 'numbers'in public and 'numbers'in actual:
        keys=public['numbers'].keys() & actual['numbers'].keys()
        if keys:
            pairs=sorted((abs(public['numbers'][k]-actual['numbers'][k]),k)for k in keys)
            result['numbers']=dict(common=len(keys),max_abs=pairs[-1][0],max_key=pairs[-1][1])
    return result

def readable_cube(cache,path):
    """ISIS 3 legacy PVL has EndGroup and EndObject. GDAL requires underscores.

    If present, only expand these closing tokens in a temporary header copy,
    using its NUL padding before the unchanged StartByte. Independently prove
    byte identity for the entire stored core and everything beyond it.
    """
    with cache.open('rb')as f:header=f.read(65536)
    if not re.search(rb'(?m)^[ \t]*EndObject[ \t]*$',header):
        os.link(cache,path)
        return None
    if (len(header)!=65536 or not header.startswith(b'Object = IsisCube\n') or
        not re.search(rb'(?m)^[ \t]*StartByte[ \t]*=[ \t]*65537[ \t]*$',header)
        or b'^Core' in header):raise ValueError('Unexpected legacy ISIS header')
    label=header.rstrip(b'\0')
    if not label.endswith(b'\nEnd\n'):raise ValueError('Unexpected end of label')
    converted,n=re.subn(rb'(?m)^([ \t]*)End(Group|Object)([ \t]*)$',rb'\1End_\2\3',label)
    if n<2 or len(converted)>len(header):raise ValueError('Insufficient label padding')
    buf=converted.ljust(len(header),b'\0')
    checksum=hashlib.sha256()
    with cache.open('rb')as f,path.open('xb')as g:
        f.seek(len(header))
        g.write(buf)
        for part in iter(lambda:f.read(1048576),b''):
            g.write(part)
            checksum.update(part)
    with path.open('rb')as f:
        if f.read(len(header))!=buf or hashlib.file_digest(f,'sha256').digest()!=checksum.digest():
            raise ValueError('Stored raster changed')
    return dict(pvl_closing_tokens=n,start_byte=len(header)+1,unchanged_tail_sha256=checksum.hexdigest())

def measure_image(path,kit,c,name):
    from pixels import scan,check
    from checks import radiometry
    from osgeo import gdal
    original=c['pixels'][name]
    ref=c['reference']['files'][name]
    from tracking import is_tracking,Tracking
    if is_tracking(path):
        tracker=Tracking(path)
        shape=[tracker.nx,tracker.ny,1]
        gt=tracker.transform
    else:
        ds=gdal.OpenEx(str(path),gdal.OF_RASTER,allowed_drivers=['ISIS2','ISIS3'])
        shape=[ds.RasterXSize,ds.RasterYSize,ds.RasterCount]
        gt=ds.GetGeoTransform(can_return_null=True)
        ds=None
    geometry=dict(shape=shape,transform=list(gt)if gt is not None else None)
    info=scan(path)
    profile=radiometry(path)
    matched=shape==ref['raster']['shape'] and info['types']==original['types']
    change=None
    if matched:
        raw=check(path,kit/'validation/pixels',original,ref.get('encoding'))
        change={k:raw[k]for k in ('status','samples','different','over','max_abs','first','special','max_dn_error')if k in raw}
        if raw.get('sha256')!=info['sha256']:raise ValueError('Two reads disagree '+name)
    value=dict(**info,radiometry=profile,geometry=geometry)
    return value,change

def image_metadata(public,actual):
    if not actual or 'raster'not in actual:return None
    geo=public['geometry']
    geo2=actual['raster']
    shape=geo['shape']==geo2['shape']
    mapmatch=not compare({'raster':geo['transform']},{'raster':geo2.get('geotransform')})[1]
    bands=not compare({'radiometry':public['radiometry']},{'radiometry':actual.get('radiometry')})[1]
    return dict(shape=shape,geotransform=mapmatch,radiometry=bands)

def image_result(entry,actual,pixels):
    public=entry['public']
    grid=image_metadata(public,actual)
    if not grid or not pixels:return dict(result='NO_RESULT')
    if (not grid['shape'] or public['types']!=pixels.get('types') or public['samples']!=pixels.get('samples')):
        return dict(result='GRID_OR_TYPE',metadata=grid)
    if 'sha256'not in pixels:return dict(result='NO_RESULT',metadata=grid)
    if public['sha256']==pixels['sha256']:
        return dict(result='PIXEL_EXACT',metadata=grid,over=0)
    base=entry['linux_sha256']
    if pixels['sha256']==base and entry['to_linux'] is not None:detail=entry['to_linux']
    elif public['sha256']==base:detail=pixels
    else:
        # Only output hashes and comparisons with Linux are available. A
        # triangle inequality cannot determine per-pixel tolerance here.
        return dict(result='HASH_DIFF_ONLY',metadata=grid)
    result='PIXEL_CLOSE' if detail.get('over')==0 else 'PIXEL_DIFF'
    return dict(result=result,metadata=grid,over=detail.get('over'))

def prepare(kit,area,pattern=''):
    from osgeo import gdal
    gdal.UseExceptions()
    gdal.SetConfigOption('GDAL_PAM_ENABLED','NO')
    gdal.SetConfigOption('GDAL_DISABLE_READDIR_ON_OPEN','EMPTY_DIR')
    import checks
    plan,digest=readplan(kit)
    release=read(kit/'release.json')
    if release['plan_sha256']!=digest:raise ValueError('Plan changed')
    bykey=links(plan)
    index=read(area/'inventory.json')
    paths=read(kit/'validation/upstream-coverage.json')['folders']
    entries={}
    for key,source in index['files'].items():
        if pattern and not re.search(pattern,key):continue
        parent,sep,leaf=key.partition('/truth/')
        if (not sep or parent not in paths or not leaf or any(q in ('','.','..') for q in leaf.split('/'))
            or not re.fullmatch(r'[0-9a-f]{32}(?:-\d+)?',source['etag'])):raise ValueError('Bad key '+key)
        cache=area/'cache'/source['etag']
        if (cache.is_symlink() or cache.stat().st_size!=source['bytes'] or
            filehash(cache)!=source['sha256']):raise ValueError('Damaged truth data '+key)
        entry=dict(**source,app=paths[parent]['app'])
        entries[key]=entry
        if len(entries)%100==0:print('Checked',len(entries),collections.Counter(v.get('method')for v in entries.values()if v.get('method')),flush=True)
        matches=bykey.get(key,[])
        if len(matches)!=1:
            entry.update(method='NO_NAME_LINK'if not matches else 'MULTIPLE_MATCHES',related=paths[parent]['tests'])
            continue
        (c,name),=matches
        ref=c['reference']['files'][name]
        entry.update(test=c['id'],file=name)
        with tempfile.TemporaryDirectory(prefix='comparison-',dir=area)as d:
            path=Path(d)/Path(leaf).name
            if name in c.get('pixels',{}) and path.suffix.lower()=='.cub':
                legacy=readable_cube(cache,path)
                if legacy:entry['legacy_label']=legacy
            else:os.link(cache,path)
            if name in c.get('pixels',{}) and path.suffix.lower()=='.cub':
                entry.update(method='PIXELS',linux_sha256=c['pixels'][name]['sha256'])
                try:entry['public'],entry['to_linux']=measure_image(path,kit,c,name)
                except RuntimeError as exc:
                    entry.update(method='UNREADABLE_IMAGE',reason=type(exc).__name__)
                    print('Review public raster',key,str(exc)[:100],flush=True)
                    continue
                entry['linux']=image_result(entry,ref,c['pixels'][name])
            else:
                try:obj=subset(path,ref,entry)
                except (ValueError,KeyError,RuntimeError,UnicodeError)as exc:
                    entry.update(method='UNREADABLE_FIELD',reason=type(exc).__name__)
                    print('Review field set',key,str(exc)[:100],flush=True)
                    continue
                if not obj:entry.update(method='NO_COMMON_SCHEMA');continue
                if list(obj)==['size']:entry['method']='SIZE'
                elif 'content'in obj:entry['method']='SUMMARY'
                elif 'pointing'in obj:entry['method']='ATTITUDE'
                else:entry['method']='FIELDS'
                entry.update(public=obj,linux=measure_text(obj,ref))
    return dict(build=release['id'],plan_sha256=digest,source=index['url'],tool=filehash(Path(__file__)),
            legacy_headers=sum('legacy_label' in item for item in entries.values()),
            scope='Published generic application truth tree. For artifacts marked legacy_label only PVL group/object closing words in a temporary header were expanded within the initial NUL-padded 65,536 bytes. The stored bytes from StartByte to the end were verified to match the published file. Exact original directory and output name required. Variations in kernels, inputs, parameterization and shell postprocessing can affect comparison. Counts are diagnostic and separate from the native tests. SHA-256 pixel identity does not compare labels. FIELDS and SUMMARY compare only captured fields, not whole files. SIZE is a length comparison only.',
            inventory_sha256=filehash(area/'inventory.json'),entries=entries)

def compare_run(data,records):
    comparisons={}
    for key,entry in data['entries'].items():
        if 'public'not in entry:continue
        row=records.get(entry['test'],{})
        item=row.get('observed',{}).get('files',{}).get(entry['file'])
        if entry['method']=='PIXELS':
            pixels=row.get('pixels',{}).get(entry['file'])
            direct=row.get('published',{}).get(entry['file'])
            if direct:
                values=direct['pixels']
                result={'EXACT':'PIXEL_EXACT','CLOSE':'PIXEL_CLOSE','DIFFERENT':'PIXEL_DIFF','FORMAT':'GRID_OR_TYPE'}[values['status']]
                value=dict(result=result,metadata=direct['metadata'])
                if 'over'in values:value['over']=values['over']
                comparisons[key]=value
            else:comparisons[key]=image_result(entry,item,pixels)
        else:comparisons[key]=measure_text(entry['public'],item)
    return comparisons

def totals(entries,observations):
    coverage=collections.defaultdict(collections.Counter)
    geometry=collections.Counter()
    for key,row in entries.items():
        result=observations.get(key)
        coverage[row['method']][result['result']if result else 'NOT_COMPARED']+=1
        if result and row['method']=='PIXELS':
            fields=result.get('metadata')
            if not fields:geometry['missing']+=1
            elif all(fields.values()):geometry['shape_transform_radiometry_match']+=1
            else:
                geometry['different']+=1
                for k,v in fields.items():
                    if not v:geometry[k]+=1
    return dict(methods={k:dict(v)for k,v in sorted(coverage.items())},grids=dict(geometry))

def attach(kit,table,observations):
    data=read(table)
    plan,digest=readplan(kit)
    index=read(table.parent/'inventory.json')
    if (data['tool']!=filehash(Path(__file__)) or data['plan_sha256']!=digest or
        data['build']!=read(kit/'release.json')['id'] or data['inventory_sha256']!=filehash(table.parent/'inventory.json') or
        data['entries'].keys()!=index['files'].keys()):raise ValueError('Public comparison profile mismatch')
    bykey=links(plan)
    for key,r in data['entries'].items():
        if any(r[f]!=v for f,v in index['files'][key].items()):raise ValueError('Published product identity changed')
        if 'test'in r:
            (case,filename),=bykey[key]
            if r['test']!=case['id'] or r['file']!=filename:raise ValueError('Invalid output linkage')
            if r['method']=='PIXELS' and r['linux_sha256']!=case['pixels'][filename]['sha256']:
                raise ValueError('Reference checksum changed')
            if r['method']=='PIXELS':
                bound=plan['published'][case['id']][filename]
                if (bound['source']!=key or bound['file_sha256']!=r['sha256'] or
                    bound.get('legacy_label')!=r.get('legacy_label') or
                    r['public']!=dict(**bound['pixels'],radiometry=bound['radiometry'],geometry=bound['geometry'])):
                    raise ValueError('Packaged stream differs from independently read public image '+key)
        elif len(bykey.get(key,[]))==1:raise ValueError('Missing product')
    if sum(r['method']=='PIXELS'for r in data['entries'].values())!=620:
        raise ValueError('Incomplete public cube coverage')
    data['wine']=compare_run(data,observations)
    data['summary']=dict(generic_files=len(data['entries']),unique_objects=index['objects'],
        folders=len({k.split('/truth/')[0]for k in data['entries']}),
        linux=totals(data['entries'],{key:v['linux']for key,v in data['entries'].items()if 'linux'in v}),
        wine=totals(data['entries'],data['wine']))
    return data

def add_isis_comparison(data,kit,linux_folder,records):
    """Keep the two native comparisons with each unmodified published cube.
    A difference in the generic archive is not an assertion about the port.
    """
    from public_run import audit
    info,linux=audit(kit,linux_folder)
    plan,_=readplan(kit)
    counts=collections.Counter()
    for source,entry in data['entries'].items():
        if entry['method']!='PIXELS':continue
        key,name=entry['test'],entry['file']
        base=linux[key]['published'][name]
        trial=records.get(key,{}).get('published',{}).get(name,{})
        value=trial.get('cubediff',{'status':'NOT_RUN'})
        origin=base['cubediff']
        entry['isis']=dict(tolerance=plan['published'][key][name]['tolerance'],linux=origin,wine=value)
        counts[origin['status']+' / '+value['status']]+=1
    if sum(counts.values())!=info['summary']['images']:raise ValueError('Incomplete public native comparisons')
    info['scope']='The original, hash-checked generic cube was passed to ISIS cubediff on each platform. Compare=Different is retained even with exit 0. The effective Makefile tolerance applies to valid DN. Different dimensions and execution failures are reported separately. No statistics-only fallback or full make test is claimed.'
    info['paired_status']=dict(counts)
    data['isis']=info
    return info

def check_native_table(data,plan,records):
    """Verify the two-way cubediff table against the frozen plan and Wine journal."""
    from public_cube import validate
    specs=plan['published']
    required={(key,name) for key,values in specs.items() for name in values}
    seen=set()
    pairs=collections.Counter()
    linux=collections.Counter()
    wine=collections.Counter()
    for source,row in data['entries'].items():
        if row['method']!='PIXELS':
            if 'isis' in row:raise ValueError('Unexpected cubediff diagnostic for '+source)
            continue
        key,name=row['test'],row['file']
        if (key,name) in seen or (key,name) not in required:raise ValueError('Unexpected cube mapping '+source)
        seen.add((key,name))
        spec=specs[key][name]
        compare=row['isis']
        if (spec['source']!=source or row['sha256']!=spec['file_sha256']
            or spec['tolerance']!=compare['tolerance']):raise ValueError('Source or tolerance changed '+source)
        expected=records[key].get('published',{}).get(name,{})
        if compare['wine']!=expected.get('cubediff',{'status':'NOT_RUN'}):
            raise ValueError('Wine and public comparison differ '+source)
        reference=compare['linux']
        native=compare['wine']
        shape=row['linux']['metadata']['shape']
        validate(spec,reference,shape)
        if reference['status'] not in ('IDENTICAL','DIFFERENT','GRID_MISMATCH'):
            raise ValueError('Reference comparison incomplete '+source)
        if native['status']!='NOT_RUN':validate(spec,native,expected['metadata']['shape'])
        linux[reference['status']]+=1
        wine[native['status']]+=1
        pairs[reference['status']+' / '+native['status']]+=1
    info=data['isis']
    if (seen!=required or len(seen)!=info['summary']['images'] or dict(linux)!=info['summary']['cubediff']
        or dict(pairs)!=info['paired_status']):raise ValueError('Incomplete public cubediff table')
    return dict(linux=dict(linux),wine=dict(wine),pairs=dict(pairs))

def compare_isis(data,records):
    histogram=collections.Counter()
    changed=[]
    for key,item in data['entries'].items():
        if 'isis'not in item:continue
        case=item['test']
        name=item['file']
        returned=records.get(case,{}).get('published',{}).get(name,{}).get('cubediff',{})
        status=returned.get('status','NOT_RUN')
        host=item['isis']['linux']
        test=item['isis']['wine']
        histogram[host['status']+' / '+status]+=1
        if any(returned.get(k)!=test.get(k)for k in ('status','valid','special','first','max_dn','exit')):
            changed.append(dict(test=case,file=name,linux=host,wine=test,actual=returned or {'status':'NOT_RUN'}))
    return dict(linux_to_actual=dict(histogram),difference_from_wine=changed)

def save(folder,data):
    s=data['summary']
    if s['generic_files']!=len(data['entries']) or s['wine']!=totals(data['entries'],data['wine']):
        raise ValueError('Public product counts changed')
    table=io.StringIO(newline='')
    writer=csv.writer(table,delimiter='\t',lineterminator='\r\n')
    writer.writerow(['上游程序','上游测试目录','通用参考产物','Windows 流程','比较范围','Linux 对公开参考',
                     'Wine 对公开参考','Wine 尺寸','仿射变换','波段标定','超差像元数（可复核时）','cubediff 容差','Linux cubediff','Wine cubediff','Linux 有效像元超差','Wine 有效像元超差',
                     'Linux 特殊像元差异','Wine 特殊像元差异','公开文件 SHA-256'])
    for key,r in sorted(data['entries'].items()):
        parent,leaf=key.split('/truth/',1)
        windows=data['wine'].get(key,{})
        linux=r.get('isis',{}).get('linux',{})
        native=r.get('isis',{}).get('wine',{})
        fields=windows.get('metadata')or {}
        def signal(k):return ('一致'if fields[k]else '有差异') if k in fields else ''
        writer.writerow([r['app'],parent,leaf,r.get('test',''),r['method'],r.get('linux',{}).get('result','NOT_COMPARED'),
                         windows.get('result','NOT_COMPARED'),signal('shape'),signal('geotransform'),signal('radiometry'),
                         windows.get('over',''),linux.get('tolerance',''),linux.get('status',''),native.get('status',''),
                         linux.get('valid',''),native.get('valid',''),linux.get('special',''),native.get('special',''),r['sha256']])
    (folder/'public-products.tsv').write_bytes(table.getvalue().encode('utf-8-sig'))
    return s

if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('kit',type=Path)
    p.add_argument('area',type=Path)
    p.add_argument('--pattern',default='')
    args=p.parse_args()
    area=args.area.resolve()
    obj=prepare(args.kit.resolve(),area,args.pattern)
    dst=area/('partial.json'if args.pattern else 'table.json')
    dst.write_text(json.dumps(obj,allow_nan=False,indent=1)+'\n',encoding='utf8')
    print('Compared',len(obj['entries']),collections.Counter(v['method']for v in obj['entries'].values()))
    print(totals(obj['entries'],{k:v['linux']for k,v in obj['entries'].items()if 'linux'in v}))
