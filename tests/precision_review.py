"""Separate scientific diagnostics. Never override any native test verdict."""
import csv,gzip,io,json,math,re,shutil,zipfile
from package_identity import filehash
from pathlib import Path

JITTER=('R-hijitter-default','T-hijitter-withCrop','W-T-hijitter-withCrop')
CAMERAS={'CPP-ClipperPushBroomCameraTests':('Nac','Wac'),'OBJ-DawnVirCamera':('Vir',)}

def encode(z):
    return int(math.copysign(math.floor(abs(z)+0.5),z))

def check_spots(control,key,name,value):
    """Check the old sites independently of whether any new differences exist."""
    expected=control['stable'][key][name]
    start=expected['first_line']-1
    sites=control['prior_spots'][name]
    seen=set()
    matches=traced=0
    for pt in value['prior']:
        xy=(pt['sample'],pt['line']+start)
        if xy in seen:raise ValueError('Duplicate historical site')
        seen.add(xy)
        a,b=pt['integer_codes']
        if not all(type(code) is int and -32768<=code<=32767 for code in (a,b)):
            raise ValueError('Bad signed word')
        matches+=int(a==b)
        for side,code in [('linux',a),('windows',b)]:
            v=pt[side]
            # The trace is intentionally sparse. A future shift outside its
            # window is reported as missing, never inferred from a neighbour.
            if v is None and side=='windows':continue
            if len(v)!=4 or not all(map(math.isfinite,v)) or encode(v[3])!=code:
                raise ValueError('Rounding inconsistent with sampled raster')
        traced+=int(pt['windows'] is not None)
    if len(sites)!=len(seen) or set(map(tuple,sites))!=seen:raise ValueError('Wrong historical sites')
    if len(seen)-matches>value['over']:raise ValueError('Uncounted pixel difference')
    return matches,traced

def closure(kit,work,env,control,camera):
    """Forward and inverse the exact same points and latitude pairs as the Linux run."""
    from driver import run_process
    ref=control['cameras'][camera]
    folder=work/('inverse-'+camera)
    folder.mkdir()
    image=folder/'frame.cub'
    if camera=='Vir':
        case=json.loads((kit/'validation/class-index.json').read_bytes())['cases']['DawnVirCamera']
        shutil.copyfile(kit/case['media'][ref['item']]['path'],image)
    else:
        with zipfile.ZipFile(kit/'validation/cpp-data.zip') as bundle:
            with bundle.open(ref['item']) as s,image.open('xb')as d:shutil.copyfileobj(s,d)
    if filehash(image)!=ref['sha256']:raise ValueError('Camera input changed')
    def measure(mode,points):
        with (folder/'points.txt').open('w',encoding='ascii',newline='\n') as f:
            for a,b in points:f.write(f'{a},{b}\n')
        args=[str(kit/'bin/campt.exe'),'from=frame.cub','to='+mode+'.csv','format=flat',
              'usecoordlist=yes','coordlist=points.txt','coordtype='+mode]
        r=run_process(args,folder,env,180)
        if r['exit']:raise ValueError('campt '+mode+' exit '+str(r['exit'])+' '+r['text'][-250:])
        out=[]
        with (folder/(mode+'.csv')).open(encoding='utf-8-sig',newline='')as f:
            for row in csv.DictReader(f):
                values=[row[k]for k in ('Sample','Line','PlanetocentricLatitude','PositiveEast360Longitude')]
                if row['Error'].upper()!='NULL' or not all(math.isfinite(float(v))for v in values):
                    raise ValueError('Invalid camera position')
                out.append(values)
        if len(out)!=len(points):raise ValueError('Incomplete point list')
        return out
    forward=measure('image',ref['points'])
    inverse=measure('ground',[r[2:]for r in forward]+ref['anchors'])
    return camera_summary(ref,forward,inverse)

def camera_summary(ref,forward,inverse):
    def maximum(a,b,first):
        return max(abs(float(x[i])-float(y[i])) for x,y in zip(a,b,strict=True) for i in (first,first+1))
    return dict(image=forward,ground=inverse,forward_deg=maximum(forward,ref['image'],2),
                inverse_pixels=maximum(inverse,ref['ground'],0),
                closure=maximum(inverse[:-2],ref['points'],0),
                linux_closure=maximum(ref['ground'][:-2],ref['points'],0),
                anchor_shift=maximum(inverse[-2:-1],inverse[-1:],0))

def probe(kit,folder,env,control,task):
    from driver import run_process
    program=kit/'tests/precision-probe.exe'
    if filehash(program)!=control['optics']['native']:raise ValueError('Different diagnostic program')
    r=run_process([str(program),task],folder,env,150)
    if r['exit']:raise ValueError(f"Probe {task} exited with {r['exit']} "+r['text'][-250:])
    return r['text'].strip()

def ray_measurement(ref,rows):
    baseline=ref['rows']
    if not rows or len(rows)!=len(baseline):raise ValueError('Wrong number of camera points')
    for row,b in zip(rows,baseline,strict=True):
        if len(row)!=6 or row[:2]!=b[:2] or not all(map(math.isfinite,row)):
            raise ValueError('Unexpected camera point')
    def error(i):
        return max(abs(r[j]-b[j]) for r,b in zip(rows,baseline,strict=True) for j in (i,i+1))
    return dict(rows=rows,angle_deg=error(2),inverse_pixels=error(4),
                closure=max(abs(r[i+4]-r[i])for r in rows for i in (0,1)))

def rays(kit,folder,env,control,cam):
    ref=control['optics']['cameras'][cam]
    if filehash(folder/'frame.cub')!=ref['sha256']:raise ValueError('Changed probe input')
    with (folder/'measure.txt').open('x',encoding='ascii',newline='\n')as f:
        for x,y in control['cameras'][cam]['points']:f.write(f'{x} {y}\n')
    probe(kit,folder,env,control,'camera')
    rows=[list(map(float,r.split())) for r in (folder/'measure.out').read_text(encoding='ascii').splitlines()]
    return ray_measurement(ref,rows)

def stable_images(kit,work,control,row):
    """Check every native integer code against an independent area-weight calculation.
    Match the trace only by output coordinates, never by image content.
    """
    from pixels import stream,blob
    import numpy as np,hashlib
    key=row['id']
    result={}
    for i,name in enumerate(control['strips']):
        frame=work/name
        reference=control['stable'][key][name]
        width,height=reference['shape']
        start=reference['first_line']-1
        original=row['pixels'][name]
        if original['types']!=['<i2'] or original['samples']!=width*height:
            raise ValueError('Expected a single signed-word raster')
        if row['observed']['files'][name]['encoding']!=reference['encoding']:
            raise ValueError('Different DN encoding')
        data=kit/'tests/precision'
        linux=data/('boundary'+str(i)+'.gz')
        raw=work/('trace-'+(frame.name if not start else 'raw'+str(i)+'.cub')+'.raw')
        def index(values):
            if len(values)%48:raise ValueError('Truncated rounding data')
            records=np.frombuffer(values,dtype='<f8').reshape((-1,6))
            if not np.isfinite(records).all():raise ValueError('Non-finite rounding data')
            return {(int(x),int(y)):list(map(float,vals)) for x,y,*vals in records
                    if 1<=x<=width and start<y<=start+height}
        lh=index(gzip.decompress(linux.read_bytes()))
        wh=index(raw.read_bytes()) if raw.is_file()else {}
        maximum=special=over=boundary=0
        sample=[]
        prior=[]
        # These are locations only. The producer has already finished, and
        # both integer values are taken from the rasters being streamed.
        spots=control.get('prior_spots',{}).get(name,[])
        digest=hashlib.sha256()
        measured=hashlib.sha256()
        source=kit/'validation/pixels' if start else data
        with gzip.open(blob(source,reference['sha256']),'rb') as f:
            for band,line,arr in stream(frame):
                if band!=1 or arr.shape[1]!=width:raise ValueError('Unexpected raster dimensions')
                ref=f.read(arr.nbytes)
                digest.update(ref)
                measured.update(arr.tobytes())
                other=np.frombuffer(ref,dtype='<i2').reshape(arr.shape)
                for col,full_line in spots:
                    index_y=full_line-start-line-1
                    if not 0<=index_y<len(arr):continue
                    if not 1<=col<=width:raise ValueError('Historical column out of range')
                    loc=(col,full_line)
                    codes=[int(v[index_y,col-1]) for v in (other,arr)]
                    prior.append(dict(sample=col,line=full_line-start,linux=lh[loc],
                                      windows=wh.get(loc),integer_codes=codes))
                yy,xx=np.nonzero(other!=arr)
                if not len(xx):continue
                x=arr[yy,xx].astype('int32')
                y=other[yy,xx].astype('int32')
                over+=len(xx)
                special+=int(((x<-32752)|(y<-32752)).sum())
                maximum=max(maximum,int(abs(x-y).max()))
                for j in np.flatnonzero(abs(x-y)==1):
                    col=int(xx[j])+1
                    at=int(yy[j])+line+1
                    w=wh.get((col,at+start))
                    l=lh.get((col,at+start))
                    if not w or not l:continue
                    if (encode(w[3])==x[j] and encode(l[3])==y[j] and
                        abs(w[3]-l[3])<0.004 and min(x[j],y[j])>=-32752):
                        boundary+=1
                        if len(sample)<64:
                            sample.append(dict(sample=col,line=at,linux=l,windows=w))
            if f.read(1)or digest.hexdigest()!=reference['sha256']or measured.hexdigest()!=original['sha256']:
                raise ValueError('Bad trace reference or different raster')
        result[name]=dict(over=over,special=special,max_code=maximum,boundary=boundary,
                          near_half=len(wh),positions=sample,reference=reference['sha256'],
                          measured=original['sha256'])
        if 'prior_spots' in control:
            result[name]['prior']=prior
            check_spots(control,key,name,result[name])
    return result

def capture(kit,work,env,plan,row):
    key=row['id']
    if row.get('status') not in ('PASS','REVIEW'):return
    ctrl=plan['precision']
    if key in CAMERAS:
        row['inverse_camera']={cam:closure(kit,work,env,ctrl,cam)for cam in CAMERAS[key]}
        if 'optics' in ctrl:
            row['native_camera']={cam:rays(kit,work/('inverse-'+cam),env,ctrl,cam)for cam in CAMERAS[key]}
    if key=='OBJ-DatabaseFactory' and 'optics' in ctrl:
        row['driver_probe']=probe(kit,work,env,ctrl,'driver')
        if row['driver_probe']!='QMYSQL VALID CLOSED REMOVED':raise ValueError('Qt driver lifecycle not verified')
    if key in JITTER:
        row['stable_images']=stable_images(kit,work,ctrl,row)

def explain(plan,row):
    """A description of additional evidence, kept distinct from the original status."""
    key=row['id']
    ctrl=plan['precision']
    d=row.get('details',{})
    if row.get('precision_error'):return '诊断异常，见逐条日志'
    if row['status'] not in ('PASS','REVIEW'):return '未完成'
    if 'science_checks' in plan.get('diagnosis',{}):
        if key=='OBJ-ProcessExportPds4':
            from class_dates import replay
            from inventory import inventory
            case=next(c for c in inventory(plan) if c['id']==key)
            return replay(plan['diagnosis']['science_checks']['pds4'],case,row)
        if key=='CPP-UnitTestImagePolygon':
            from science_review import assess
            from inventory import inventory
            case=next(c for c in inventory(plan) if c['id']==key)
            return assess(plan,case,row)+'。保留上游轮廓，另测可见地表首个交点'
    if key in JITTER:
        measured=row['stable_images']
        if set(measured)!=set(ctrl['strips']):raise ValueError('Missing CCD')
        matches=traced=total=0
        for name,v in measured.items():
            if v['reference']!=ctrl['stable'][key][name]['sha256'] or v['measured']!=row['pixels'][name]['sha256']:
                raise ValueError('Mismatch between measurements')
            if not (0<=v['boundary']<=v['over']<=row['pixels'][name]['samples']):
                raise ValueError('Invalid difference count')
            if (v['over']==0)!=(v['reference']==v['measured']):raise ValueError('Pixel count contradicts raster digest')
            if 'prior_spots' in ctrl:
                m,t=check_spots(ctrl,key,name,v)
                matches+=m
                traced+=t
                total+=len(v['prior'])
        delta=sum(v['over'] for v in measured.values())
        edge=sum(v['boundary'] for v in measured.values())
        peak=max(v['max_code']for v in measured.values())
        special=sum(v['special']for v in measured.values())
        historical=f'上轮差异位置编码一致 {matches}/{total}，量化前记录齐全 {traced}/{total}。' if total else ''
        return f'局部插值 Linux 对照相差 {delta} 个整数像元，最大差 {peak} 级，特殊值差 {special} 个。已复核跨半整数边界 {edge} 个。'+historical
    if key in CAMERAS:
        probes=row['inverse_camera']
        lines=[]
        for cam in CAMERAS[key]:
            sample=probes[cam]
            if sample!=camera_summary(ctrl['cameras'][cam],sample['image'],sample['ground']):
                raise ValueError('Camera round trip inconsistent')
            line=f"{cam} CSV 反算与 Linux 最大差 {sample['inverse_pixels']:.5g} 像素，往返最大差 {sample['closure']:.5g} 像素"
            if 'optics' in ctrl:
                raw=row['native_camera'][cam]
                if raw!=ray_measurement(ctrl['optics']['cameras'][cam],raw['rows']):
                    raise ValueError('Native camera measurement inconsistent')
                line+=f"，直接调用与 Linux 最大差 {raw['angle_deg']:.5g} 度、{raw['inverse_pixels']:.5g} 像素"
            lines.append(line)
        return '。'.join(lines)
    if 'dem_pair' in row:
        second=row['dem_pair']
        return '修正地形求交与适用的网格取整后，独立 Linux 对照 '+second['status']+'，像元超差 '+str(sum(int(v['over'])for v in second['pixels'].values()))
    if key=='T-tgocassismos-default':
        same=True
        for name,g in ctrl['cassis'].items():
            actual=row['observed']['files'][name]
            same &= (row['pixels'][name]==g['versus_original'] and actual['raster']['shape']==g['shape']
                     and actual['radiometry']==g['radiometry'] and actual['raster']['geotransform']==g['origin'])
        return '独立取整对照主图、跟踪图、标定与公共区域均一致，原多余行全部为空' if same else '拼接结果须进一步检查'
    if key=='OBJ-ProcessMapMosaic':
        return ('公共区和修正后的 Linux 网格相同，额外边界为空' if d['same_common_grid'] and d['grid']==ctrl['mosaic']
                else '网格或像元有差异')
    if key=='T-ringspt-imagePosition':
        v=row['field_check']
        return f"核对 {v['numeric']} 个数值及文件名、UTC，字段超差 {v['rejected']} 个，最大绝对差 {v['maximum']:.6g}"
    if key.startswith('T-thmbasemap1-'):
        values=plan['themis_radii']['workflows'][key]['two_pass']['values']
        diff=max(abs(a-b)for a,b in zip(values,row['diagnostic_values'],strict=True))
        note=f'半径标准差相对独立两遍计算最大差 {diff:.7g} 米'
        if 'corrected_radii' in ctrl:
            fixed=ctrl['corrected_radii']['cases'][key]['values']
            change=max(abs(a-b)for a,b in zip(fixed,row['diagnostic_values'],strict=True))
            note+=f'，采用修正地形的两遍对照最大差 {change:.7g} 米'
        return note
    if row['status']=='PASS':return '原断言通过'
    if key=='CPP-FunctionalTestsCamstats':
        text=next(iter(row['issues'].values()))
        value=float(re.search(r'LocalRadiusStandardDeviation"\) evaluates to ([-+.0-9eE]+)',text)[1])
        note=f"标准差与 Linux 逐点精确求和相差 {abs(value-ctrl['radius']['exact']):.7g} 米"
        if 'corrected_radii' in ctrl:
            note+=f"，采用修正地形的精确对照相差 {abs(value-ctrl['corrected_radii']['stream']['exact']):.7g} 米"
        return note
    if key=='CPP-FunctionalTestsShadow':
        msg=row['issues']['DemCube.FunctionalTestShadowTime']
        count=int(re.search(r'evaluates to (\d+),',msg)[1])
        return f"本次求交 {count} 次，独立关闭边界缓存的 Linux 对照 {ctrl['shadow']} 次"
    if key=='OBJ-ImageOverlapSet':
        shape=d.get('wkt')
        if shape:return f"保留方向循环对齐 {shape['rings']} 个环，{shape['vertices']} 个顶点一致"
    if key=='CPP-FunctionalTestsIsisminer_c935ce0f6686':
        shape=d['wkb']
        return f"仅环起点变化 {shape['cyclic_only']} 项，其他差异 {shape['others']} 项，字节相同顶点 {shape['identical_ordered_vertices']} 个"
    if key=='OBJ-DatabaseFactory' and d.get('extra_driver')=='mysql':
        if 'optics' in ctrl:
            if row['driver_probe']!='QMYSQL VALID CLOSED REMOVED':raise ValueError('Driver diagnostic missing')
            return '仅多出 MySQL 驱动。已在本地创建并移除有效的 QMYSQL 实例，全程未打开数据库连接'
        return 'Windows 额外提供 MySQL 驱动，未连接外部数据库'
    return '请检查原始日志'

def table(plan,records):
    out=io.StringIO(newline='')
    w=csv.writer(out,delimiter='\t',lineterminator='\r\n')
    w.writerow(['用例','原始判定','原基准超差像元','额外检查，保留原始判定'])
    notes={}
    for row in records:
        key=row['id']
        if key not in plan['review_ids']:continue
        try:note=explain(plan,row)
        except Exception as exc:note='诊断数据不完整，需检查 '+type(exc).__name__
        px=row.get('pixels',{})
        count=sum(v['over'] for v in px.values())if px and all(isinstance(v.get('over'),int)for v in px.values())else ''
        notes[key]=note
        w.writerow([key,row['status'],count,note])
    return notes,out.getvalue().encode('utf-8-sig')
