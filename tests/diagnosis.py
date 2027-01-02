"""Recompute scientific controls from the journal. Primary verdicts are immutable.

The same code also runs on the Linux return reader. It only needs the local plan
and the recorded observations. A missing observation can never count as a match.
"""
from collections import Counter
import copy,csv,io,math,re,statistics
from comparison import compare
from inventory import inventory,pixel_consistency
from precision_review import JITTER,CAMERAS,check_spots

GEOMETRY=('S-network-noproj','R-thmproc-vis','W-R-thmproc-vis')
BASEMAP=('T-thmbasemap1-dayonly','T-thmbasemap1-nightonly')
CASSIS='T-tgocassismos-default'
MOSAIC='OBJ-ProcessMapMosaic'
CAMSTATS='CPP-FunctionalTestsCamstats'
SHADOW='CPP-FunctionalTestsShadow'
DRIVER='OBJ-DatabaseFactory'
CLIPPER='CPP-ClipperPushBroomCameraTests'
VIR='OBJ-DawnVirCamera'
REGRESS=('T-ringspt-imagePosition',JITTER[2],'CPP-FunctionalTestsIsisminer_c935ce0f6686','OBJ-ImageOverlapSet')
REVIEW=(*GEOMETRY,*BASEMAP,CASSIS,MOSAIC,*JITTER[:2],CAMSTATS,SHADOW,DRIVER,*CAMERAS)

def review_ids(plan):
    if 'science_checks' in plan['diagnosis']:
        from class_dates import KEY
        from science_review import POLYGON
        return (*REVIEW,POLYGON,KEY)
    return REVIEW

def require(test,message):
    if not test:raise ValueError(message)

def exact_pixels(ref,row):
    actual=row['pixels']
    require(set(actual)==set(ref) and len(ref)>0,'影像清单不一致')
    for name,target in ref.items():
        require(all(actual[name][k]==target[k] for k in ('sha256','samples','types')),
                '影像摘要或尺寸不一致 '+name)

def measured(ref,row):
    require(set(ref)==set(row['observed']) and
            set(ref.get('files',{}))==set(row['observed'].get('files',{})),'产物清单不同')
    n,issues=compare(ref,row['observed'])
    require(n>0 and not issues,'数值或标签有差异 '+(issues[0]['key'] if issues else ''))

def only_assertions(case,row,expected):
    require(row['ids']==case['ids'] and len(case['ids'])==row['checks'] and
            row['exit']==1 and set(row['issues'])==set(expected) and
            row['cpp']=={k:'FAIL' if k in expected else 'PASS' for k in case['ids']} and
            set(expected)<=set(case['ids']),'上游子测试或失败列表变化')
    for name in expected:
        require(row['issues'][name].count('evaluates to')<=3 and
                len(re.findall(r'\.cpp:\d+',row['issues'][name]))==1,'出现额外断言')

def single_change(row,expected,got,overlays=('upstream','cross')):
    d=row['details']
    require(row['exit']==d['linux_exit']==0,'类测试退出异常')
    for source in overlays:
        diff=d[source]
        require(diff['status']=='DIFFERENT' and diff['errors']==1 and
                diff['lines']==diff['expected_lines'] and diff['first']['expected']==expected and
                diff['first']['observed']==got,'类测试出现额外变化')

def terrain(ref,lines):
    records=iter(lines)
    shape,r=next(records).split()
    radius=float(r)
    require(shape=='EquatorialCylindricalShape' and abs(radius-ref['radius_km'])<1.e-9,'MOLA 半径异常')
    radial=tangent=invalid=0
    for model in (0,1):
        for h in (.001,.1,.2,1.,200.):
            for sign in (-1.,1.,-2.,2.,0.):
                v=list(map(float,next(records).split()))
                require(v[:3]==[model,h,sign] and all(map(math.isfinite,v)),'射线顺序或数值异常')
                hit=sign<0 or (model==1 and sign==0 and h<=.2)
                require(v[3:5]==[hit,hit] and len(v)==(9 if hit else 5),'求交状态异常')
                if sign==0:tangent+=1
                else:radial+=1
                if hit:
                    x,y,z,ground=v[5:]
                    require(abs(math.hypot(x,y,z)-ground)<1.e-6 and z==0,'地形高度残差超限')
                    if sign==0:
                        require(x==radius+h and y>0,'切向交点不在正向射线上')
                    else:
                        require(abs(x-radius)<1.e-6 and y==0 and x<radius+h,'向下射线偏离已知地表')
        require(next(records).split()==['invalid',str(model),'10'],'异常向量测试不完整')
        invalid+=10
    hits=0
    worst=0.
    for h,q,y in ref['traces']:
        v=next(records).split()
        require(v[0]=='horizon' and list(map(float,v[1:3]))==[h,q] and
                v[3]==str(int(y is not None)) and len(v)==(4 if y is None else 7),'首个交点有差异')
        if y is not None:
            x,d,z=map(float,v[4:])
            require(d>0 and z==0 and abs(x-(radius+h+q*d))<1.e-9 and
                    abs(d-y)<1.e-8,'射线偏移或发生穿透')
            hits+=1
            worst=max(worst,abs(d-y)*1000.)
    require(len(ref['traces'])==108 and next(records,None) is None,'近地平线测量不完整')
    return dict(radial=radial,tangent=tangent,invalid=invalid,hits=hits,misses=len(ref['traces'])-hits,max_y_m=worst)

def limb(ref,lines):
    require(len(lines)==len(ref['rays'])==331,'水星边缘探测记录不完整')
    hits=multiple=0
    peak=0.
    for raw,r in zip(lines,ref['rays'],strict=True):
        values=list(map(float,raw.split()))
        t,n=r[8:]
        hit=t is not None
        require(len(values)==(12 if hit else 9) and all(map(math.isfinite,values)) and
                values[:3]==[r[0],r[1],int(hit)],'水星边缘视线命中或顺序变化')
        o,d=values[3:6],values[6:9]
        require(math.dist(o,r[2:5])<1.e-9 and math.dist(d,r[5:8])<1.e-12,
                '水星相机位置或方向变化')
        if hit:
            hits+=1
            multiple+=int(n>1)
            norm=math.hypot(*r[5:8])
            point=[x+t*y/norm for x,y in zip(r[2:5],r[5:8])]
            delta=math.dist(point,values[9:])
            require(delta<1.e-8,'水星首个可见交点不同')
            peak=max(peak,1000.*delta)
    require(hits==239 and multiple==54,'水星射线覆盖有误')
    return dict(hits=hits,misses=len(lines)-hits,multiple=multiple,max_m=peak)

def optics(plan,row,case):
    ctrl=plan['precision']
    refs=plan['diagnosis']['axes']
    key=row['id']
    count=0
    errors=[]
    require(set(row['observations'])==set(CAMERAS[key]),'相机数据不全')
    for name in CAMERAS[key]:
        a=row['native_camera'][name]
        b=row['inverse_camera'][name]
        require(a['rows']==ctrl['optics']['cameras'][name]['rows'] and
                a['angle_deg']==a['inverse_pixels']==0 and
                all(b[k]==ctrl['cameras'][name][k] for k in ('image','ground')),'正反算与 Linux 不一致')
        for line,ref,cam in zip(row['observations'][name],refs[name],a['rows'],strict=True):
            fields=line.split()
            values=list(map(float,fields[1:]))
            require(fields[0]=='Ellipsoid' and len(values)==16 and
                    values==ref['measured'] and values[:2]+values[-2:]==cam[:4],
                    '相机光线、椭球或坐标与 Linux 不一致')
            require(max(abs(cam[i]-cam[i+4])for i in (0,1))<.001,'闭合差达到千分之一像素')
            errors.append(ref['error_m'])
            count+=1
    if key==CLIPPER:
        names=['ClipperPbCube.ClipperPushBroomCamera'+n+'Test' for n in ('Nac','Wac')]
        only_assertions(case,row,names)
        for which,test in zip(('Nac','Wac'),names):
            anchor,=[entry for entry in refs[which] if entry['old'] is not None]
            values=re.search(r'Expected equality of these values:\s+cam->UniversalLatitude\(\)\s+'
                             r'Which is: ([.\deE+-]+)\s+([.\deE+-]+)\s*\Z',row['issues'][test])
            require(values and [float(x) for x in values.groups()]==[anchor['measured'][-2],anchor['old']],
                    '上游纬度差异不符合光线实测')
    else:
        d=row['details']
        require(d['cross']['status']=='MATCH' and d['cross']['errors']==0 and
                d['normalized']==d['linux_sha256'],'Dawn 跨平台结果不同')
        anchor,=[entry for entry in refs['Vir'] if entry['old'] is not None]
        expected='Latitude off by: '+format(anchor['measured'][-2]-anchor['old'],'.16f')
        single_change(row,'Latitude OK',expected,('upstream',))
    return '浮点末位',f'{count} 个位置的光线、坐标和反算与 Linux 一致，三轴椭球独立复算最大位置差 {max(errors):.4g} 米'

def jitter(plan,row,cases):
    key=row['id']
    ctrl=plan['precision']
    pair=ctrl['stable'][key]
    obs=row['observed']['files']
    if key==JITTER[0]:reference=plan['diagnosis']['full']
    else:reference=cases[JITTER[2]]['reference']
    measured(reference,row)
    images=row['stable_images']
    require(set(images)==set(pair)==set(ctrl['strips']) and len(pair)==3,'HiRISE CCD 不全')
    total=0
    check=0
    for n,target in pair.items():
        val=images[n]
        require(val['reference']==val['measured']==target['sha256']==row['pixels'][n]['sha256'] and
                not val['positions'] and val['over']==val['special']==val['max_code']==val['boundary']==0,
                '局部插值全图不同 '+n)
        require(row['pixels'][n]['samples']==math.prod(target['shape']) and
                obs[n]['encoding']==target['encoding'] and obs[n]['raster']['shape']==target['shape']+[1],
                'HiRISE 数据类型、尺寸或标定变化')
        total+=math.prod(target['shape'])
        check_spots(ctrl,key,n,val)
        for point in val['prior']:
            require(point['windows'] is not None and len(set(point['integer_codes']))==1,'历史位置缺少记录或编码不同')
            check+=1
    remaining={n:e for n,e in cases[key]['pixels'].items() if n not in pair}
    require(set(row['pixels'])==set(remaining)|set(pair),'HiRISE 输出数量不同')
    exact_pixels(remaining,dict(pixels={n:row['pixels'][n] for n in remaining}))
    require(check==9 and all(obs[n]==reference['files'][n]for n in
            ('output/red4.stats.pvl','output/red5.stats.pvl','output/red6.stats.pvl')),'历史记录或统计量有差异')
    angles=obs['output/cktable.csv']['pointing']
    reg=row['registration']
    fixed=ctrl['independent']['linux']['fixed']
    require(angles==reference['files']['output/cktable.csv']['pointing'] and len(angles['epochs'])==1701 and
            [r['rows'] for r in reg['tables']]==plan['diagnosis']['registration'] and
            reg['appjit']==fixed['appjit'] and reg['solution']['selected']==fixed['selected'] and
            reg['solution']['margin']==fixed['margin'],'配准、姿态或拟合不一致')
    note=f'同算法 {total:,} 个编码一致，历史 9/9，统计量、35 条配准和 1,701 个姿态时刻一致'
    if 'pitch' in plan['diagnosis']:
        require(row.get('pitch_mode')=='legacy' and row.get('pitch_source')=='unset'
                and row.get('pitch_log')=='original','未确认无覆盖设置的上游默认行为')
        note='上游默认模式'+note
        if key==JITTER[0]:
            from jitter_pitch import check
            note+='。'+check(plan,row)
    if key!=JITTER[2]:
        pub=row['published'][ctrl['strips'][0]]['pixels']
        require(pub['sha256']==pair[ctrl['strips'][0]]['sha256'] and pub['status']=='DIFFERENT',
                '未记录公开图差异')
        note+=f"。历史模式对旧版公开 RED4 超差 {pub['over']:,} 个，仍单列"
    return '插值算法、俯仰率单位' if key!=JITTER[2] else '回归',note

def assess(plan,cases,row):
    key=row['id']
    if 'science_checks' in plan['diagnosis']:
        import class_dates,science_review
        if key==class_dates.KEY or key in science_review.TESTS:
            require(not row.get('precision_error') and not row.get('diagnosis_error') and
                    row['status'] in ('PASS','REVIEW') and row['checks']>0,'附加复核未完成')
            if key==class_dates.KEY:
                return '运行日期',class_dates.replay(plan['diagnosis']['science_checks']['pds4'],cases[key],row)
            message=science_review.assess(plan,cases[key],row)
            if key==science_review.POLYGON:
                return '地形首交点及旧轮廓基准',message+'。外接框、质心和 24 条视线符合修正对照'
            source,note=assess_primary(plan,cases,row)
            return source,message+'。'+note
    return assess_primary(plan,cases,row)

def assess_primary(plan,cases,row):
    key=row['id']
    case=cases[key]
    diag=plan['diagnosis']
    ctrl=plan['precision']
    require(row['status'] in ('REVIEW','PASS') and not row.get('precision_error') and
            not row.get('diagnosis_error') and row['checks']>0,'未完成测量，检查原始日志')
    if 'steps' in case:
        require([s['tool'] for s in row['steps']]==[s[0] for s in case['steps'] if not s[0].startswith('@')]
                and all(s['exit']==0 for s in row['steps']),'命令缺失或失败')
        if case.get('pixels'):pixel_consistency(case['pixels'],row['pixels'])
    if key in REGRESS:require(row['status']=='PASS','原已过项未通过')
    if key in JITTER:return jitter(plan,row,cases)
    if key in REGRESS:return '回归','原断言通过'
    if key in plan.get('warp_review',{}).get('controls',{}):
        from warp_review import assess
        return '插值模式',assess(plan,case,row)
    if key in GEOMETRY:
        ref=case['dem_pair']
        other=row['dem_pair']
        require(other['status']=='PASS' and not other['differences'] and other['id']==ref['id'],
                '地形配对检查失败')
        exact_pixels(ref['pixels'],row)
        exact_pixels(ref['pixels'],other)
        measured(ref['reference'],row)
        desc='修正地形标志及自动网格' if ref['grid_oracle'] else '修正地形标志'
        return '旧求交实现',f"{desc}后与 Linux 的 {len(ref['pixels'])} 幅栅格逐字节相同"
    if key in BASEMAP:
        r=ctrl['corrected_radii']['cases'][key]
        exact_pixels(r['pixels'],row)
        primary=copy.deepcopy(case['reference'])
        fields=plan['themis_radii']['fields']
        expected=[m['exact'] for m in diag['radii'][key]]
        require(len(expected)==len(fields)==3 and
                all(abs(x-y)<1.e-9 for x,y in zip(expected,r['values'],strict=True)),'半径对照不一致')
        primary['stdout']['numbers'].update(zip(fields,expected))
        measured(primary,row)
        current=[row['observed']['stdout']['numbers'][field]for field in fields]
        diff=max(abs(x-y) for x,y in zip(current,expected))
        require(current==row['diagnostic_values'] and diff<1.e-7,'半径统计异常')
        return '旧方差算法',f'影像与修正地形后的 Linux 一致，3 个标准差对精确求和最大差 {diff:.4g} 米'
    if key==CASSIS:
        measured(diag['cassis'],row)
        require(set(row['pixels'])==set(ctrl['cassis']) and len(row['pixels'])==2,'主图或跟踪图缺失')
        for n,ref in ctrl['cassis'].items():
            a=row['pixels'][n]
            g=a['common_grid']
            require(a==ref['versus_original'] and a['sha256']==ref['sha256']==g['reference_prefix_sha256']
                    and g['raw_differences']==0 and g['trailing_pixels']==g['trailing_nulls']==g['width'],
                    '拼接公共区或边界不一致')
        return '旧网格取整','主图、来源编号图各 13,595,720 个公共区像元一致，旧图各多一行 4,490 个空值'
    if key==MOSAIC:
        d=row['details']
        single_change(row,'3271','3270')
        a,b=d['grid'],d['linux_grid']
        require(a==ctrl['mosaic'] and b['size']==[a['size'][0],a['size'][1]+1] and
                b['geotransform']==a['geotransform'] and b['shared_sha256']==a['shared_sha256'] and
                b['common']==a['common'] and b['border_count']==b['border_nulls']==a['size'][0],
                '拼接公共区或边界不一致')
        return '旧网格取整','7,243,050 个公共区像元一致，旧图多一行 2,215 个空值'
    if key in CAMERAS:return optics(plan,row,case)
    if key==DRIVER:
        single_change(row,'0','1')
        require(row['details']['extra_driver']=='mysql' and row['driver_probe']=='QMYSQL VALID CLOSED REMOVED'
                and row['observations']['database']==['mysql 1 sqlite insert commit rollback read remove'],
                '数据库驱动或事务检查失败')
        return '驱动配置','额外提供 MySQL 驱动，未联网。SQLite 内存写入、提交、回滚、读取和释放通过'
    if key==CAMSTATS:
        test='CamStats.FunctionalTestCamstatsDefaultParameters'
        only_assertions(case,row,[test])
        groups=re.findall(r'LocalRadiusStandardDeviation"\) evaluates to ([-+.0-9eE]+),',row['issues'][test])
        require(len(groups)==1,'标准差断言不完整')
        values=row['observations']['radii']
        require(len(values)==10000 and all(math.isfinite(x) and abs(x-y)<1.e-6
                for x,y in zip(values,diag['sample_m'],strict=True)),'原始半径样本偏离 Linux')
        exact=statistics.stdev(values)
        value=float(groups[0])
        diff=abs(value-exact)
        require(diff<1.e-10 and abs(value-ctrl['corrected_radii']['stream']['exact'])<1.e-10,
                '标准差与独立精确求和不一致')
        info=terrain(diag['relief'],row['observations']['terrain'])
        note=f"10,000 点精确复算差 {diff:.4g} 米。另测 50 条射线及 20 个异常向量，火星近地平线 {info['hits']} 命中、{info['misses']} 未命中，交点 Y 坐标最大差 {info['max_y_m']:.4g} 米"
        if 'limb' in diag:
            rays=limb(diag['limb'],row['observations']['limb'])
            note+=f"。水星 331 条视线，{rays['hits']} 命中、{rays['misses']} 未命中，首个交点最大差 {rays['max_m']:.4g} 米"
        return '旧方差算法',note
    if key==SHADOW:
        test='DemCube.FunctionalTestShadowTime'
        only_assertions(case,row,[test])
        hits=re.findall(r'NumRayDemIntersections"\]\) evaluates to (\d+),',row['issues'][test])
        probe=row['observations']['shadow']
        sample=cases['S-terrain-shadow']
        expected=sample['reference']['stdout']['numbers']['numraydemintersections']
        require(hits==[str(ctrl['shadow'])] and ctrl['shadow']==expected and probe['status']=='PASS'
                and probe['observed']['stdout']['numbers']['numraydemintersections']==expected and
                [s['exit']for s in probe['steps']]==[0,0],'阴影求交计数与无缓存对照不符')
        exact_pixels(sample['pixels'],probe)
        measured(sample['reference'],probe)
        return '旧缓存计数',f'求交 {int(expected):,} 次，独立重跑同一时间和地形的 10,000 个像元与无缓存 Linux 一致'
    raise ValueError('未识别的专项用例')

def evaluate(plan,records):
    cases={c['id']:c for c in inventory(plan)}
    selected=review_ids(plan)
    require(len(REVIEW)==14 and len(set(selected+REGRESS))==len(selected)+4==len(plan['review_ids']) and
            set(plan['review_ids'])==set(selected+REGRESS),'专项清单有变动')
    controls=plan.get('warp_review',{}).get('controls',{})
    out=io.StringIO(newline='')
    sheet=csv.writer(out,delimiter='\t',lineterminator='\r\n')
    sheet.writerow(['用例','本轮分组','原标准','独立核验','差异来源','依据或待查原因'])
    rows={}
    for item in records:
        key=item['id']
        if key not in plan['review_ids'] and key not in controls:continue
        require(key not in rows,'重复记录')
        group='复核' if key in selected or key in controls else '回归'
        try:
            source,note=assess(plan,cases,item)
            verdict='MATCH'
        except Exception as exc:
            source='需检查'
            note=(type(exc).__name__+' '+str(exc)).replace('\n',' ').replace('\r',' ').replace('\t',' ')[:240]
            verdict='CHECK'
        rows[key]=dict(group=group,primary=item['status'],control=verdict,source=source,note=note)
        sheet.writerow([key,group,item['status'],verdict,source,note])
    counts=dict(Counter(v['control'] for v in rows.values()))
    return dict(counts=counts,rows=rows),out.getvalue().encode('utf-8-sig')
